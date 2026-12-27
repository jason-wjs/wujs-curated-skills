"""Collect one metadata snapshot on the target, without a shell or persistent files."""
import datetime
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess


def decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate JSON key")
        return obj

    return json.loads(raw, object_pairs_hook=unique)


def utc(t=None):
    dt = datetime.datetime
    tz = datetime.timezone.utc
    return (dt.now(tz) if t is None else dt.fromtimestamp(t, tz)).isoformat()


def command(argv, allow_missing_pid=False):
    proc = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL,
                          env=dict(os.environ, LC_ALL="C", TZ="UTC"), timeout=4)
    if allow_missing_pid and proc.returncode == 1 and not proc.stdout.strip() and not proc.stderr:
        return None
    if proc.returncode != 0:
        raise ValueError("command failed")
    return proc.stdout.decode("utf-8").strip()


def process(pid):
    # No argv, environment, executable name, or process tree.
    raw = command(["ps", "-p", str(pid), "-o", "stat=", "-o", "%cpu=", "-o", "lstart="],
                  allow_missing_pid=True)
    if raw is None:
        return {"state": "not_observed"}
    status, cpu, start = raw.split(maxsplit=2)
    percent = float(cpu)
    if not re.fullmatch(r"[DIKRSTUWXZt][A-Za-z0-9+<>=/.-]*", status) or not (
        math.isfinite(percent) and percent >= 0
    ):
        raise ValueError("unexpected process data")
    stamp = datetime.datetime.strptime(start, "%a %b %d %H:%M:%S %Y")
    return {"state": "observed", "stat": status, "cpu_pct": percent,
            "start_utc": stamp.replace(tzinfo=datetime.timezone.utc).isoformat()}


def metadata(name):
    try:
        st = Path(name).lstat()
    except FileNotFoundError:
        return {"state": "absent"}
    if not stat.S_ISREG(st.st_mode):
        return {"state": "not_regular"}
    return {"state": "present", "bytes": st.st_size, "modified_utc": utc(st.st_mtime)}


def disk(name):
    usage = shutil.disk_usage(name)
    return {"total_bytes": usage.total, "free_bytes": usage.free}


def memory():
    if platform.system() == "Darwin":
        return {"total_bytes": int(command(["sysctl", "-n", "hw.memsize"])),
                "available_bytes": None}
    fields = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            amount, unit = value.split()
            if unit != "kB":
                raise ValueError("unexpected memory unit")
            fields[key] = int(amount) * 1024
    return {"total_bytes": fields["MemTotal"], "available_bytes": fields.get("MemAvailable")}


def gpus():
    raw = command(["nvidia-smi", "--query-gpu=index,utilization.gpu,memory.used,memory.total",
                   "--format=csv,noheader,nounits"])
    if not raw:
        raise ValueError("missing GPU data")
    result = []
    for row in raw.splitlines():
        idx, util, used, total = [v.strip() for v in row.split(",")]
        pct = None if util in ("N/A", "[N/A]", "[Not Supported]") else int(util)
        if (pct is not None and not 0 <= pct <= 100) or min(int(idx), int(used), int(total)) < 0:
            raise ValueError("invalid GPU counters")
        result.append({"index": int(idx), "utilization_pct": pct, "used_mib": int(used),
                       "total_mib": int(total)})
    return result


def queue(ids):
    # Only emit whitelisted states. Status JSON can include command lines and secrets.
    tasks = decode(command(["pueue", "status", "--json"]))["tasks"]
    if not isinstance(tasks, dict):
        raise ValueError("unrecognized queue")
    result = {}
    for number in ids:
        key = str(number)
        task = tasks.get(key)
        if key not in tasks:
            result[key] = "not_observed"
            continue
        tag = task.get("status") if isinstance(task, dict) else None
        if isinstance(tag, dict) and len(tag) == 1:
            tag = next(iter(tag))
        result[key] = tag if tag in ("Running", "Paused", "Queued", "Stashed", "Locked", "Done") else "unknown"
    return result


def collect(options):
    host = platform.node()
    report = {"host": host, "sampled_utc": utc()}
    if host != options["host"]:
        return dict(report, state="host_mismatch")
    missing = []
    issues = {}

    def observe(label, fn, *args):
        try:
            return fn(*args)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError,
                subprocess.TimeoutExpired) as exc:
            missing.append(label)
            if isinstance(exc, PermissionError):
                issues[label] = "permission_denied"
            elif isinstance(exc, FileNotFoundError):
                issues[label] = "not_found"
            elif isinstance(exc, subprocess.TimeoutExpired):
                issues[label] = "command_timeout"
            return {"state": "unknown"}

    for key, fn in (("pid", process), ("log", metadata), ("artifact", metadata), ("disk", disk)):
        if options[key]:
            report[key] = {str(v): observe(f"{key}[{i}]", fn, v)
                           for i, v in enumerate(options[key])}
    if options["mem"]:
        report["mem"] = observe("mem", memory)
    if options["gpu"]:
        report["gpu"] = observe("gpu", gpus)
    if options["pueue_id"]:
        phases = observe("pueue", queue, options["pueue_id"])
        if "pueue" in missing:
            phases = {str(number): "unknown" for number in options["pueue_id"]}
        elif "unknown" in phases.values():
            missing.append("pueue")
        report["pueue"] = phases
    report["unknown"] = missing
    if issues:
        report["issues"] = issues
    report["state"] = "partial" if missing else "ok"
    return report
