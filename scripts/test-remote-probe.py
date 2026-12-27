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
assert sys.argv[1:] == ['-p',sys.argv[2],'-o','stat=','-o','%cpu=','-o','lstart=']
assert os.environ['TZ']=='UTC'
if sys.argv[2]=='1':sys.exit(1)
if sys.argv[2]=='2':sys.exit('secret')
print('S  125.7  Fri Jan  2 01:00:10 2026')
""")
        result = self.cli("--pid", "1", "--pid", "2", "--pid", "3", code=1)
        self.assertEqual(["pid[1]"], result["unknown"])
        self.assertEqual("not_observed", result["pid"]["1"]["state"])
        self.assertEqual("unknown", result["pid"]["2"]["state"])
        self.assertEqual("2026-01-02T01:00:10+00:00", result["pid"]["3"]["start_utc"])
        self.assertEqual(125.7, result["pid"]["3"]["cpu_pct"])

    def test_malformed_process_does_not_leak_or_claim_an_identity(self):
        for value in ("S secret", "secret 1 Fri Jan 2 01:00:00 2026",
                      "R nan Fri Jan 2 01:00:00 2026", "S 10 missing date",
                      "S 0 Fri Jan 99 01:00:00 2026", ""):
            self.tool("ps", f"print({value!r})")
            result = self.cli("--pid", "1", "--pid", "1", "--disk", str(self.tmp), code=1)
            self.assertEqual(["pid[0]"], result["unknown"])
            self.assertEqual({"state": "unknown"}, result["pid"]["1"])
            self.assertIn("total_bytes", result["disk"][str(self.tmp)])

    def test_transport_requires_requested_fields_and_no_unsolicited_data(self):
        data = dict(state="ok", host=HOST, sampled_utc="2026-01-02T01:00:00+00:00", unknown=[])
        for extra in ({}, {"pid": {"1": {"state": "not_observed"}}, "debug": "secret"},
                      {"pid": {"1": {"state": "observed", "stat": "secret"}}},
                      {"pid": {"1": {"state": "unknown"}}},
                      {"pid": {"1": {"state": "not_observed"}}, "sampled_utc": "yesterday"}):
            self.tool("ssh", f"print({json.dumps(dict(data, **extra))!r})")
            self.assertEqual("unknown", self.cli("--ssh", "test", "--pid", "1", code=2)["state"])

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

    def test_transport_diagnostics_do_not_echo_remote_text_or_assert_an_outcome(self):
        for status, detail, reason in (
            (255, "secret: Permission denied (publickey).", "ssh_authentication"),
            (255, "Host key verification failed. secret", "ssh_host_key"),
            (255, "ssh: connect to host secret port 22: Connection timed out", "ssh_timeout"),
            (255, "unrecognized secret", "ssh_transport"),
            (1, "Permission denied (publickey). secret", "remote_command"),
            (0, "unexpected secret", "invalid_reply"),
        ):
            self.tool("ssh", f"import sys\nprint({detail!r}, file=sys.stderr)\nsys.exit({status})")
            self.assertEqual({"state": "unknown", "reason": reason},
                             self.cli("--ssh", "node", "--pid", "6", code=2))

    def test_partial_access_reports_keep_other_observations_and_redact_details(self):
        probe = runpy.run_path(str(SCRIPTS / "collect.py"))
        path = str(self.tmp / "log")
        opts = dict(host=HOST, pid=[], disk=[], log=[path], artifact=[], mem=False, gpu=False, pueue_id=[])
        with patch("pathlib.Path.lstat", side_effect=PermissionError("secret")):
            a = probe["collect"](opts)
        self.assertNotIn("secret", json.dumps(a))
        self.assertEqual({"log[0]": "permission_denied"}, a["issues"])
        b = self.cli("--log", path)
        self.assertEqual([a["issues"], {}], self.diff(a, b, code=1)["issues"])
        for bad in ({"log[0]": "secret"}, {"log[1]": "permission_denied"}, ["secret"]):
            self.diff(dict(a, issues=bad), b, code=2)

    def test_unavailable_or_timed_out_tools_are_distinguishable(self):
        result = self.cli("--gpu", "--pueue-id", "1", code=1)
        self.assertEqual({"gpu": "not_found", "pueue": "not_found"}, result["issues"])
        probe = runpy.run_path(str(PROBE))
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("ssh", 1)):
            result = probe["remote"]("node", {"host": HOST})
        self.assertEqual("probe_timeout", result["reason"])
        self.assertEqual("ssh_unavailable", self.cli("--ssh", "node", code=2)["reason"])

    def test_indexed_failures_follow_the_path_when_request_order_changes(self):
        a = dict(host=HOST, sampled_utc="2026-01-02T01:00:00+00:00", state="partial",
                 log={"/a": {"state": "unknown"}, "/b": {"state": "absent"}},
                 gpu={"state": "unknown"}, unknown=["log[0]", "gpu"],
                 issues={"log[0]": "permission_denied", "gpu": "not_found"})
        b = dict(a, sampled_utc="2026-01-02T01:00:02+00:00",
                 log={"/b": {"state": "unknown"}, "/a": {"state": "absent"}})
        delta = self.diff(a, b, code=1)
        self.assertEqual(["/a", "/b"], list(delta["log"]))
        self.assertEqual([a["issues"], {"log[1]": "permission_denied", "gpu": "not_found"}],
                         delta["issues"])
        self.assertEqual(["/b", "/a"], list(b["log"]))

    def test_equivalent_utc_strings_are_the_same_observation(self):
        stamp = "2026-01-02T01:00:00"
        def sample(end, fraction):
            when = stamp + fraction + "+00:00"
            return dict(host=HOST, sampled_utc=end, state="ok", unknown=[],
                        log={"/a": {"state": "present", "bytes": 1, "modified_utc": when}},
                        pid={"7": {"state": "observed", "stat": "R", "cpu_pct": 1, "start_utc": when}})
        a = sample("2026-01-02T01:00:10+00:00", "")
        b = sample("2026-01-02T01:00:11+00:00", ".000000")
        delta = self.diff(a, b)
        self.assertEqual("same_start", delta["pid"]["7"]["identity"])
        self.assertFalse(delta["log"]["/a"]["mtime_changed"])

    def test_bad_arguments_are_rejected_before_transport(self):
        self.tool("ssh", "open('unwanted','w').close()")
        for arg in ("--ssh=-oLocalCommand=x", "--ssh=a;whoami", "--pid=-1", "--pid=0",
                    "--pueue-id=-1", "--log=local.name"):
            self.assertIsNone(self.cli("--ssh", "node", arg, code=2))
        self.assertFalse((self.tmp / "unwanted").exists())

    def diff(self, first, second, code=0):
        a, b = self.tmp / "a.json", self.tmp / "b.json"
        a.write_text(json.dumps(first))
        b.write_text(json.dumps(second))
        r = subprocess.run([sys.executable, "-I", "-B", str(SCRIPTS / "compare.py"), str(a), str(b)],
                           cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(code, r.returncode, r)
        self.assertNotIn("secret", r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return json.loads(r.stdout) if r.stdout else None

    def test_changes_keep_pid_reuse_and_file_replacement_distinct(self):
        log = self.tmp / "new log"
        log.write_text("secret")
        self.tool("ps", "print('R+  1.0  Fri Jan 2 01:00:10 2026')")
        args = ["--pid", "7", "--log", str(log), "--artifact", str(self.tmp / "out"),
                "--disk", str(self.tmp)]
        first = self.cli(*args)
        log.write_text("short")
        (self.tmp / "out").write_text("secret")
        second = self.cli(*args)
        first["sampled_utc"] = "2026-01-02T01:00:11+00:00"
        second["sampled_utc"] = "2026-01-02T01:00:19+00:00"
        change = self.diff(first, second)
        self.assertEqual(8, change["elapsed_seconds"])
        self.assertEqual(-1, change["log"][str(log)]["bytes_delta"])
        self.assertEqual(["absent", "present"], change["artifact"][str(self.tmp / "out")]["states"])
        self.assertIn("free_bytes_delta", change["disk"][str(self.tmp)])
        self.assertEqual("same_start", change["pid"]["7"]["identity"])
        second["pid"]["7"]["start_utc"] = "2026-01-02T01:00:16+00:00"
        self.assertEqual({"identity": "different_start"}, self.diff(first, second)["pid"]["7"])

    def test_refuse_unmatched_or_invalid_samples(self):
        first = self.cli("--artifact", str(self.tmp / "a"))
        first["sampled_utc"] = "2026-01-02T01:00:10+00:00"
        second = dict(first, sampled_utc="2026-01-02T01:00:20+00:00")
        for bad in (first, dict(second, host="other"), dict(second, sampled_utc="bad"),
                    dict(second, artifact={"/different": {"state": "absent"}}),
                    dict(second, artifact={"/a": {"state": "present", "bytes": "secret"}}),
                    dict(second, pid={"1": {"state": "not_observed"}}),
                    dict(second, state="unknown"), ["secret"], {}, None):
            self.assertIsNone(self.diff(first, bad, code=2))
        self.diff(second, first, code=2)

    def test_compare_partial_then_recovered_without_guessing(self):
        args = ["--pid", "7", "--gpu", "--pueue-id", "4", "--artifact", str(self.tmp / "out")]
        a = self.cli(*args, code=1)
        self.tool("nvidia-smi", "print('0, 5, 100, 2000')")
        self.tool("pueue", """print('{"tasks":{"4":{"status":"Queued","command":"secret"}}}')""")
        self.tool("ps", "print('S  0.0  Fri Jan 2 01:00:10 2026')")
        b = self.cli(*args)
        result = self.diff(a, b, code=1)
        self.assertEqual("unknown", result["pid"]["7"]["state"])
        self.assertEqual({"4": "unknown"}, result["pueue"][0])
        self.assertEqual("Queued", result["pueue"][1]["4"])
        self.assertEqual(100, result["gpu"][1][0]["used_mib"])
        self.assertEqual("partial", result["state"])

    def test_unavailable_queue_preserves_selectors_and_blocks_unrelated_comparisons(self):
        a = self.cli("--pueue-id", "5", "--pueue-id", "6", code=1)
        b = self.cli("--pueue-id", "5", "--pueue-id", "7", code=1)
        self.assertIsNone(self.diff(a, b, code=2))
        self.assertEqual({"5": "unknown", "6": "unknown"}, a["pueue"])
        self.tool("pueue", """print('{"tasks":{"7":{"status":"Running"}}}')""")
        self.assertIsNone(self.diff(a, self.cli("--pueue-id", "7"), code=2))
        self.assertEqual("partial", self.diff(a, self.cli("--pueue-id", "6", "--pueue-id", "5"),
                                              code=1)["state"])

    def test_transport_rejects_anonymous_queue_failure_and_duplicate_fields(self):
        data = dict(host=HOST, sampled_utc="2026-01-02T01:00:00+00:00", state="partial",
                    pueue={"state": "unknown"}, unknown=["pueue"])
        duplicate = json.dumps(dict(data, pueue={"6": "unknown"})).replace(
            '"6": "unknown"', '"6": "Done", "6": "unknown"')
        for raw in (json.dumps(data), duplicate):
            self.tool("ssh", f"print({raw!r})")
            self.assertEqual("unknown", self.cli("--ssh", "node", "--pueue-id", "6", code=2)["state"])

    def test_queue_rejects_ambiguous_job_id(self):
        self.tool("pueue", """print('{"tasks":{"8":{"status":"Done"},"8":{"status":"Running"}}}')""")
        self.assertEqual({"8": "unknown"}, self.cli("--pueue-id", "8", code=1)["pueue"])

    def test_unexpected_gpu_format_leaves_other_fields_available(self):
        for line in ("0, 101, 20, 300", "1, secret, 20, 300", "0, 0, -2, 20"):
            self.tool("nvidia-smi", f"print({line!r})")
            result = self.cli("--gpu", "--disk", str(self.tmp), code=1)
            self.assertEqual(["gpu"], result["unknown"])
            self.assertIn("free_bytes", result["disk"][str(self.tmp)])

    def test_valid_partial_reply_over_ssh(self):
        self.tool("ssh", """import sys,os
os.execv(sys.executable,[sys.executable,'-I','-B','-'])
""")
        result = self.cli("--ssh", "node", "--pid", "3", "--pueue-id", "0", "--gpu",
                          "--artifact", str(self.tmp), code=1)
        self.assertEqual("not_regular", result["artifact"][str(self.tmp)]["state"])
        self.assertEqual(["pid[0]", "gpu", "pueue"], result["unknown"])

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
