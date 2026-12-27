#!/usr/bin/env python3
"""Query one host locally or over a single SSH connection. No polling or submission."""
import argparse
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

COLLECTOR = Path(__file__).resolve().with_name("collect.py")
COMPARISON = runpy.run_path(str(COLLECTOR.with_name("compare.py")))


def remote(alias, options):
    # stdin contains the same collector used locally. No request data goes
    # into the remote shell command, including paths with spaces or quotes.
    source = COLLECTOR.read_bytes()
    request = ascii(json.dumps(options)).encode("ascii")
    program = source + b"\nprint(json.dumps(collect(json.loads(" + request + b"))))\n"
    cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
           "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
           "-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ClearAllForwardings=yes",
           "-o", "PermitLocalCommand=no", alias, "python3 -I -B -"]
    try:
        proc = subprocess.run(cmd, input=program, capture_output=True, timeout=35)
        if proc.returncode == 0:
            result = COMPARISON["decode"](proc.stdout)
            if isinstance(result, dict) and result.get("state") == "host_mismatch":
                return {"state": "host_mismatch"}
            COMPARISON["validate"](result, options)
            return result
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError,
            subprocess.TimeoutExpired):
        pass
    return {"state": "unknown", "reason": "connection_or_remote_probe"}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--host", required=True, help="expected platform.node() on the target")
    parser.add_argument("--ssh", help="trusted SSH host alias, otherwise inspect this host")
    parser.add_argument("--pid", type=int, action="append", default=[])
    parser.add_argument("--pueue-id", type=int, action="append", default=[],
                        help="task in an independently verified target queue")
    for flag in ("log", "artifact", "disk"):
        parser.add_argument("--" + flag, action="append", default=[], metavar="ABSOLUTE_PATH")
    for flag in ("gpu", "mem"):
        parser.add_argument("--" + flag, action="store_true")
    opts = vars(parser.parse_args())
    for key in ("pid", "log", "artifact", "disk", "pueue_id"):
        opts[key] = list(dict.fromkeys(opts[key]))
    alias = opts.pop("ssh")
    if alias is not None and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", alias):
        parser.error("--ssh requires a configured alias or hostname")
    if not opts["host"].strip():
        parser.error("empty host")
    if any(n < 1 for n in opts["pid"]) or any(n < 0 for n in opts["pueue_id"]):
        parser.error("expected positive PIDs and nonnegative task IDs")
    if any(not Path(p).is_absolute() for f in ("log", "artifact", "disk") for p in opts[f]):
        parser.error("use absolute target paths")
    result = remote(alias, opts) if alias else runpy.run_path(str(COLLECTOR))["collect"](opts)
    print(json.dumps(result, separators=(",", ":")))
    return {"ok": 0, "partial": 1}.get(result["state"], 2)


if __name__ == "__main__":
    sys.exit(main())
