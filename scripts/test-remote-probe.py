"""Exercise the installed command contract with no network, daemon, GPU or job."""
import json
import os
from pathlib import Path
import platform
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/tools/remote-probe/scripts"
PROBE = SCRIPTS / "snapshot.py"
HOST = platform.node()


class Snapshot(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.tmp = Path(home.name).resolve()
        self.env = dict(HOME=str(self.tmp), PATH=str(self.tmp), LC_ALL="C")

    def tool(self, name, code):
        tool = self.tmp / name
        tool.write_text(f"#!{sys.executable}\n" + code)
        tool.chmod(0o700)

    def cli(self, *args, code=0, host=HOST):
        result = subprocess.run([sys.executable, "-I", "-B", str(PROBE), "--host", host, *args],
                                cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(code, result.returncode, result)
        self.assertNotIn("secret", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def test_target_mismatch_skips_commands_and_files(self):
        self.tool("ps", "open('unwanted','w').close()")
        result = self.cli("--pid", "12", "--artifact", str(self.tmp), host="wrong.example", code=2)
        self.assertEqual("host_mismatch", result["state"])
        self.assertNotIn("artifact", result)
        self.assertNotIn("pid", result)
        self.assertFalse((self.tmp / "unwanted").exists())

    def test_log_absent_symlink_and_regular(self):
        path = self.tmp / "output"
        link = self.tmp / "pointer"
        path.write_text("secret")
        link.symlink_to(path)
        missing = str(self.tmp / "missing")
        result = self.cli("--log", str(path), "--log", str(link), "--artifact", missing,
                          "--disk", str(self.tmp))
        self.assertEqual(6, result["log"][str(path)]["bytes"])
        self.assertEqual("not_regular", result["log"][str(link)]["state"])
        self.assertEqual("absent", result["artifact"][missing]["state"])
        self.assertGreater(result["disk"][str(self.tmp)]["total_bytes"], 0)

    def test_pid_is_not_conflated_with_command_failure(self):
        self.tool("ps", """import sys, os
assert sys.argv[1:] == ['-p',sys.argv[2],'-o','stat=','-o','lstart=']
assert os.environ['TZ']=='UTC'
if sys.argv[2]=='1':sys.exit(1)
if sys.argv[2]=='2':sys.exit('secret')
print('S  Fri Jan  2 01:00:10 2026')
""")
        result = self.cli("--pid", "1", "--pid", "2", "--pid", "3", code=1)
        self.assertEqual(["pid[1]"], result["unknown"])
        self.assertEqual("not_observed", result["pid"]["1"]["state"])
        self.assertEqual("unknown", result["pid"]["2"]["state"])
        self.assertEqual("Fri Jan 2 01:00:10 2026", result["pid"]["3"]["start_utc"])

    def test_queue_minimizes_output_and_unknown_format(self):
        tasks = {"0": {"status": {"Done": {"result": "secret"}}},
                 "1": {"status": "Paused", "command": "secret"},
                 "2": {"status": {"Running": {"start": "secret"}}},
                 "4": {"status": "unexpected secret"}}
        self.tool("pueue", "import sys\nassert sys.argv[1:]==['status','--json']\n"
                           f"print({json.dumps(dict(tasks=tasks))!r})")
        args = [item for i in range(5) for item in ("--pueue-id", str(i))]
        result = self.cli(*args, code=1)
        self.assertEqual({"0": "Done", "1": "Paused", "2": "Running", "3": "not_observed",
                          "4": "unknown"}, result["pueue"])
        for bad in ("not json", "{}", '{"tasks":[]}'):
            self.tool("pueue", f"print({bad!r})")
            self.assertEqual(["pueue"], self.cli("--pueue-id", "0", code=1)["unknown"])

    def test_missing_tools_are_independent(self):
        result = self.cli("--pueue-id", "4", "--gpu", "--disk", str(self.tmp), code=1)
        self.assertEqual(["gpu", "pueue"], result["unknown"])
        self.assertIn("free_bytes", result["disk"][str(self.tmp)])
        self.tool("nvidia-smi", "print('0, N/A, 10, 1000\\n1, 15, 20, 2000')")
        result = self.cli("--gpu")
        self.assertIsNone(result["gpu"][0]["utilization_pct"])
        self.assertEqual(15, result["gpu"][1]["utilization_pct"])

    def test_only_one_transport_and_no_interpolated_shell_input(self):
        self.tool("ssh", """import sys, os
assert sys.argv[-2:]==['node-1','python3 -I -B -']
assert 'StrictHostKeyChecking=yes' in sys.argv
assert 'BatchMode=yes' in sys.argv
open('sent','x').close()
os.execv(sys.executable,[sys.executable,'-I','-B','-'])
""")
        path = self.tmp / "log ' 中文 $(touch unexpected);.txt"
        path.write_text("secret")
        result = self.cli("--ssh", "node-1", "--artifact", str(path), "--disk", str(self.tmp))
        self.assertEqual(6, result["artifact"][str(path)]["bytes"])
        self.assertTrue((self.tmp / "sent").exists())
        self.assertFalse((self.tmp / "unexpected").exists())

    def test_transport_errors_are_not_job_outcomes(self):
        for code in ("import sys;sys.exit('secret')", "print('secret')", "print('{}')"):
            self.tool("ssh", code)
            result = self.cli("--ssh", "node", "--pid", "1", code=2)
            self.assertEqual("unknown", result["state"])
            self.assertNotIn("pid", result)

    def test_bad_arguments_are_rejected_before_transport(self):
        self.tool("ssh", "open('unwanted','w').close()")
        for arg in ("--ssh=-oLocalCommand=x", "--ssh=a;whoami", "--pid=-1", "--pid=0",
                    "--pueue-id=-1", "--log=local.name"):
            self.assertIsNone(self.cli("--ssh", "node", arg, code=2))
        self.assertFalse((self.tmp / "unwanted").exists())

    def test_timeout_and_macos_memory(self):
        probe = runpy.run_path(str(PROBE))
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("ssh", 1)):
            self.assertEqual("unknown", probe["remote"]("node", {"host": HOST})["state"])
        collect = runpy.run_path(str(SCRIPTS / "collect.py"))
        with patch("platform.system", return_value="Darwin"), \
                patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, b"2048\n", b"")):
            self.assertEqual({"total_bytes": 2048, "available_bytes": None}, collect["memory"]())


if __name__ == "__main__":
    unittest.main()
