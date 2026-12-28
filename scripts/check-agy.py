#!/usr/bin/env python3
"""Validate installed packages with a local Antigravity CLI in a disposable home."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agy", default="agy", help="path to a local CLI binary")
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    binary = shutil.which(args.agy)
    if not binary:
        parser.error("Antigravity CLI not found, pass --agy /path/to/agy")
    binary = os.path.abspath(binary)
    with tempfile.TemporaryDirectory(prefix="curated-agy-") as tmp:
        home = Path(tmp).resolve()
        env = dict(PATH=os.environ["PATH"], HOME=str(home), TMPDIR=str(home),
                   GEMINI_HOME=str(home / ".gemini"), XDG_CONFIG_HOME=str(home / ".config"),
                   XDG_CACHE_HOME=str(home / ".cache"), AGY_CLI_DISABLE_AUTO_UPDATE="true",
                   AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1", BROWSER="/bin/false", PYTHONUTF8="1")

        def run(*command):
            proc = subprocess.run(command, env=env, cwd=home, capture_output=True,
                                  encoding="utf-8", timeout=60)
            if proc.returncode:
                raise RuntimeError(proc.stderr or proc.stdout)
            return proc.stdout

        run(sys.executable, "-I", "-B", REPO / "scripts/install.py", "--tool", "agy",
            "--profile", args.profile)
        config = home / ".gemini/config/skills.json"
        entry, = json.loads(config.read_text(encoding="utf-8"))["entries"]
        root = home / ".agents/skills"
        names = sorted(p.name for p in root.iterdir() if (p / "SKILL.md").is_file())
        if not names or entry != {"path": str(root), "include_only": names}:
            raise ValueError("manifest does not match the installed packages")

        # The native validator accepts a plugin directory. Wrap only temporary copies.
        plugin = home / "fixture"
        metadata = plugin / ".antigravity-plugin/plugin.json"
        metadata.parent.mkdir(parents=True)
        metadata.write_text(json.dumps(dict(name="curated-check", version="1.0.0",
                                            description="Skill validation fixture",
                                            author={"name": "QA"})), encoding="utf-8")
        root.rename(plugin / "skills")
        report = json.loads(run(binary, "plugin", "validate", plugin, "--strict", "--json"))
        if report["components"]["skills"] != len(names) or any(
                f["severity"] != "note" for f in report["findings"]):
            raise ValueError(f"unexpected native validation report: {report}")
        print(json.dumps({"profile": args.profile, "cli": run(binary, "--version").strip(),
                          "validated": len(names), "notes": len(report["findings"])}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"error: {error}")
