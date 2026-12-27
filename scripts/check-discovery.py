#!/usr/bin/env python3
"""Exercise local Codex discovery with disposable settings and no model turn."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]


def timed_out(*_):
    raise TimeoutError("Codex did not answer the local discovery request")


def inventory(binary, work, env):
    def send(message):
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()
        if "id" not in message:
            return
        for line in proc.stdout:
            response = json.loads(line)
            if response.get("id") == message["id"]:
                if "error" in response:
                    raise RuntimeError(response["error"])
                return response["result"]
        raise RuntimeError("Codex closed the discovery connection")

    proc = subprocess.Popen([binary, "app-server", "--stdio"], cwd=work, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    signal.alarm(25)
    try:
        client = dict(name="curated-discovery", title="Local skill check", version="1")
        send(dict(id=1, method="initialize", params=dict(clientInfo=client)))
        send(dict(method="initialized"))
        result = send(dict(id=2, method="skills/list",
                           params=dict(cwds=[str(work)], forceReload=True)))
        entry, = result["data"]
        if entry["errors"]:
            raise RuntimeError(entry["errors"])
        return entry["skills"]
    finally:
        signal.alarm(0)
        proc.stdin.close()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", default="codex", help="local CLI path")
    parser.add_argument("--profile", required=True)
    parser.add_argument("--probe-duplicate", action="store_true",
                        help="also test a second legacy copy of one curated skill")
    args = parser.parse_args()
    binary = shutil.which(args.codex)
    if not binary:
        parser.error("Codex CLI not found, pass --codex /path/to/codex")
    binary = os.path.abspath(binary)
    signal.signal(signal.SIGALRM, timed_out)
    manifest = json.loads((REPO / "manifest.json").read_text(encoding="utf-8"))
    catalog = {Path(item).name for item in manifest["skills"]}
    spec = manifest["profiles"][args.profile]
    expected = set(spec.get("include", catalog)) - set(spec.get("exclude", []))
    with tempfile.TemporaryDirectory(prefix="skill-check-") as tmp:
        home = Path(tmp).resolve()
        work = home / "work"
        for d in (work, home / ".codex", home / "tmp"):
            d.mkdir()
        env = dict(HOME=str(home), CODEX_HOME=str(home / ".codex"),
                   TMPDIR=str(home / "tmp"), PATH=os.path.dirname(binary) + ":" + os.environ["PATH"],
                   TERM="dumb", PYTHONDONTWRITEBYTECODE="1")
        command = [sys.executable, "-B", str(REPO / "scripts/install.py"), "--profile", args.profile]
        for suffix in ([], ["--check"]):
            subprocess.run(command + suffix, env=env, cwd=work, check=True, stdout=subprocess.DEVNULL)
        version = subprocess.check_output([binary, "--version"], env=env, cwd=work, text=True).strip()
        rows = [s for s in inventory(binary, work, env) if s["name"] in catalog]
        found = Counter(row["name"] for row in rows)
        if found != Counter(expected):
            raise RuntimeError(f"expected {sorted(expected)}, found {found}")
        root = home / ".agents/skills"
        for row in rows:
            path = root / row["name"] / "SKILL.md"
            if not row["enabled"] or not row["description"] or Path(row["path"]).resolve() != path:
                raise RuntimeError(f"unexpected location, status or description: {row['name']}")
        result = dict(version=version, profile=args.profile, count=len(found),
                      names=sorted(found), errors=0)
        if args.probe_duplicate:
            name = "diagnosing-bugs" if "diagnosing-bugs" in found else min(found)
            shutil.copytree(root / name, home / ".codex/skills" / name)
            result["duplicate_probe"] = [
                str(Path(row["path"]).resolve().relative_to(home))
                for row in inventory(binary, work, env) if row["name"] == name
            ]
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
