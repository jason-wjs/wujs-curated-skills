"""Exercise the admission protocol without a GPU or external queue."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/engineering/gpu-orchestration/scripts"
sys.path.insert(0, str(SCRIPTS))
import pool


class Admission(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "a#b.db"
        self.db = sqlite3.connect(self.file)
        self.addCleanup(self.db.close)
        self.now = 100
        self.config = dict(hosts=dict(a=["X", "Y"], b=["Z"]), margin=10,
                           owners=dict(hi=dict(rank=1, until=2000), lo=dict(rank=2, until=1800)))
        pool.init(self.db, pool.validate(self.config))

    def cli(self, words, db=None):
        args = pool.parser().parse_args([str(self.file)] + words.split())
        return pool.run(db or self.db, args, clock=lambda: self.now)

    def ask(self, name, seconds=50, count=1, owner="lo", host="a", extra=""):
        return self.cli(f"request {owner} {name} {host} --seconds {seconds} "
                        f"--count {count} --until 1800 {extra}")

    def test_backfill_with_margin_and_priority(self):
        self.ask("long", 61)
        self.ask("short", 60)
        self.ask("pair", 400, 2, "hi")
        obs = "--observed 100 --free X --eta Y=170"
        schedule = self.cli("plan a " + obs)["plan"]
        self.assertEqual(schedule["short"]["end"], 170)
        self.assertEqual(schedule["pair"]["start"], 170)
        self.assertEqual(schedule["long"]["start"], 580)
        with self.assertRaises(ValueError):
            self.cli("claim lo long " + obs)
        self.assertEqual(self.cli("claim lo short " + obs)["devices"], ["X"])

    def test_unknown_blocks_partial_gang(self):
        self.ask("pair", count=2, owner="hi")
        self.ask("other")
        for key in ("hi pair", "lo other"):
            with self.assertRaises(ValueError):
                self.cli(f"claim {key} --observed 100 --free X")
        self.assertEqual(self.cli("claim hi pair --observed 100 --free Y X")["devices"], ["X", "Y"])

    def test_pin_and_other_host(self):
        self.ask("x", extra="--eligible X")
        self.ask("y")
        self.ask("z", host="b")
        self.assertEqual(self.cli("claim lo y --observed 100 --free Y")["devices"], ["Y"])
        self.assertEqual(self.cli("claim lo z --observed 100 --free Z")["devices"], ["Z"])
        with self.assertRaises(ValueError):
            self.ask("mixed", extra="--eligible X Z")

    def test_lost_ack_and_late_release(self):
        self.ask("one")
        self.ask("two")
        self.cli("claim lo one --observed 100 --free X")
        self.now = 200
        for action in ("claim lo two --observed 200 --free X", "cancel lo one",
                       "release hi one --verified-idle --outcome done"):
            with self.assertRaises(ValueError):
                self.cli(action)
        self.cli("release lo one --verified-idle --outcome failed")
        with self.assertRaises(ValueError):
            self.ask("one")
        self.cli("claim lo two --observed 200 --free X")
        self.assertEqual(len(self.cli("status")["jobs"]), 1)
        self.assertEqual(len(self.cli("status --all")["jobs"]), 2)

    def test_invalid_observations(self):
        for args in ("--free X X", "--free Z", "--eta Y=80", "--free X --eta X=101",
                     "--eta X=101 X=102"):
            with self.assertRaises(ValueError):
                self.cli("plan a --observed 100 " + args)
        for observed in (69, 101):
            with self.assertRaises(ValueError):
                self.cli(f"plan a --observed {observed} --free X")

    def test_deadlines(self):
        for seconds in (0, -1, 1691):
            with self.assertRaises(ValueError):
                self.ask("bad", seconds)
        self.ask("almost", 1690)
        self.now += 1
        with self.assertRaises(ValueError):
            self.cli("claim lo almost --observed 101 --free X")
        self.cli("cancel lo almost")

    def test_concurrent_claims(self):
        self.ask("first")
        self.ask("second")
        sync = threading.Barrier(2)

        def worker(key):
            db = sqlite3.connect(self.file)
            try:
                sync.wait(timeout=5)
                return self.cli(f"claim lo {key} --observed 100 --free X", db)["id"]
            except ValueError:
                return None
            finally:
                db.close()

        with ThreadPoolExecutor(2) as threads:
            self.assertEqual(list(threads.map(worker, ["first", "second"])), ["first", None])

    def test_read_only_and_initialization(self):
        entry = [sys.executable, "-B", str(SCRIPTS / "pool.py")]
        fresh = self.file.with_name("fresh.db")
        config = self.file.with_name("config.json")
        config.write_text(json.dumps(self.config))
        self.assertNotEqual(subprocess.call(entry + [fresh, "status"], stderr=subprocess.PIPE), 0)
        self.assertFalse(fresh.exists())
        subprocess.check_output(entry + [fresh, "init", config])
        self.assertNotEqual(subprocess.call(entry + [fresh, "init", config], stderr=subprocess.PIPE), 0)
        status = json.loads(subprocess.check_output(entry + [self.file, "status"]))
        self.assertEqual(status["config"], self.config)
        self.config["hosts"]["b"] = ["X"]
        with self.assertRaises(ValueError):
            pool.validate(self.config)


if __name__ == "__main__":
    unittest.main()
