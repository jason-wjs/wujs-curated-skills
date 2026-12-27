#!/usr/bin/env python3
"""Compare two completed metadata probes locally. Never connect to a target."""
import argparse
import datetime
import json
import math
from pathlib import Path
import re
import runpy
import sys

decode = runpy.run_path(str(Path(__file__).resolve().with_name("collect.py")))["decode"]
MAPS = ("pid", "log", "artifact", "disk")
PHASES = {"Running", "Paused", "Queued", "Stashed", "Locked", "Done", "not_observed", "unknown"}


def require(condition):
    if not condition:
        raise ValueError("invalid or incomparable snapshots")


def stamp(value):
    parsed = datetime.datetime.fromisoformat(value)
    require(parsed.utcoffset() == datetime.timedelta(0))
    return parsed


def count(value):
    return type(value) is int and value >= 0


def check_item(kind, item):
    require(isinstance(item, dict))
    if kind == "pid":
        if item == {"state": "not_observed"}:
            return
        require(set(item) == {"state", "stat", "cpu_pct", "start_utc"} and item["state"] == "observed")
        require(re.fullmatch(r"[DIKRSTUWXZt][A-Za-z0-9+<>=/.-]*", item["stat"]))
        cpu = item["cpu_pct"]
        require(type(cpu) in (int, float) and math.isfinite(cpu) and cpu >= 0)
        stamp(item["start_utc"])
    elif kind == "disk":
        require(set(item) == {"total_bytes", "free_bytes"} and all(map(count, item.values())))
    elif item not in ({"state": "absent"}, {"state": "not_regular"}):
        require(set(item) == {"state", "bytes", "modified_utc"} and item["state"] == "present")
        require(count(item["bytes"]))
        stamp(item["modified_utc"])


def validate(data, request=None):
    """Fail closed at the SSH and saved-file boundaries. Never echo raw diagnostics."""
    require(isinstance(data, dict) and isinstance(data["host"], str) and data["host"].strip())
    stamp(data["sampled_utc"])
    fields = set(data) - {"host", "state", "sampled_utc", "unknown", "issues"}
    require(fields <= {*MAPS, "gpu", "mem", "pueue"})
    if request is not None:
        expected = {k for k in (*MAPS, "gpu", "mem") if request[k]}
        if request["pueue_id"]:
            expected.add("pueue")
        require(data["host"] == request["host"] and fields == expected)
    missing = []
    for kind in MAPS:
        if kind not in fields:
            continue
        group = data[kind]
        require(isinstance(group, dict) and group)
        if request is not None:
            require(list(group) == list(map(str, request[kind])))
        for i, (key, item) in enumerate(group.items()):
            require(key.isdecimal() and int(key) > 0 if kind == "pid" else Path(key).is_absolute())
            if item == {"state": "unknown"}:
                missing.append(f"{kind}[{i}]")
            else:
                check_item(kind, item)

    for kind in ("mem", "gpu", "pueue"):
        if kind not in fields:
            continue
        group = data[kind]
        if kind != "pueue" and group == {"state": "unknown"}:
            missing.append(kind)
        elif kind == "mem":
            require(set(group) == {"total_bytes", "available_bytes"} and count(group["total_bytes"]))
            require(group["available_bytes"] is None or count(group["available_bytes"]))
        elif kind == "gpu":
            require(isinstance(group, list) and group)
            for device in group:
                require(set(device) == {"index", "utilization_pct", "used_mib", "total_mib"})
                require(all(count(device[k]) for k in ("index", "used_mib", "total_mib")))
                pct = device["utilization_pct"]
                require(pct is None or (count(pct) and pct <= 100))
        else:
            require(isinstance(group, dict) and group and all(k.isdecimal() for k in group))
            if request is not None:
                require(set(group) == set(map(str, request["pueue_id"])))
            require(all(tag in PHASES for tag in group.values()))
            if "unknown" in group.values():
                missing.append(kind)
    require(data["unknown"] == missing and data["state"] == ("partial" if missing else "ok"))
    issues = data.get("issues", {})
    require(isinstance(issues, dict) and set(issues) <= set(missing))
    require(set(issues.values()) <= {"permission_denied", "not_found", "command_timeout"})
    return fields


def compare(before, after):
    fields = validate(before)
    require(fields == validate(after) and before["host"] == after["host"] and fields)
    elapsed = (stamp(after["sampled_utc"]) - stamp(before["sampled_utc"])).total_seconds()
    require(elapsed > 0)
    result = {"host": after["host"], "elapsed_seconds": elapsed,
              "state": "partial" if before["unknown"] or after["unknown"] else "ok"}
    labels = {}
    for kind in MAPS:
        if kind not in fields:
            continue
        a, b = before[kind], after[kind]
        require(a.keys() == b.keys())
        if after.get("issues"):
            # An index refers to the request order in its own sample. The
            # comparison uses the first sample's order for both observations.
            positions = {key: i for i, key in enumerate(a)}
            for i, key in enumerate(b):
                labels[f"{kind}[{i}]"] = f"{kind}[{positions[key]}]"
        result[kind] = {}
        for key, old in a.items():
            new = b[key]
            states = [old.get("state"), new.get("state")]
            if "unknown" in states:
                change = {"state": "unknown"}
            elif kind == "disk":
                change = {"free_bytes_delta": new["free_bytes"] - old["free_bytes"]}
            elif states == ["observed", "observed"]:
                same = stamp(old["start_utc"]) == stamp(new["start_utc"])
                change = {"identity": "same_start" if same else "different_start"}
                if same:
                    change.update(stat=[old["stat"], new["stat"]], cpu_pct=[old["cpu_pct"], new["cpu_pct"]])
            elif states == ["present", "present"]:
                change = {"bytes_delta": new["bytes"] - old["bytes"],
                          "mtime_changed": stamp(old["modified_utc"]) != stamp(new["modified_utc"])}
            else:
                change = {"states": states}
            result[kind][key] = change
    for kind in ("mem", "gpu", "pueue"):
        if kind in fields:
            a, b = before[kind], after[kind]
            if kind == "pueue":
                require(a.keys() == b.keys())
            result[kind] = [a, b]
    if before.get("issues") or after.get("issues"):
        later = {labels.get(k, k): v for k, v in after.get("issues", {}).items()}
        result["issues"] = [before.get("issues", {}), later]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        data = []
        for path in (args.before, args.after):
            require(path.is_file() and not path.is_symlink())
            data.append(decode(path.read_bytes()))
        result = compare(*data)
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        parser.error("use two valid probes of the same host and fields, oldest first")
    print(json.dumps(result, separators=(",", ":")))
    return int(result["state"] == "partial")


if __name__ == "__main__":
    sys.exit(main())
