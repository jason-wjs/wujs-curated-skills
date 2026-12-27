#!/usr/bin/env python3
"""Offline tests for the public comparison interface."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROGRAM = Path(__file__).resolve().parents[1] / "evals/prepare.py"


class Offline(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.out = self.root / "blinded"
        self.answers = [self.root / name for name in ("old.txt", "new.txt")]
        for path, answer in zip(self.answers, ["first", "second"]):
            path.write_text(answer)
        self.cli("blind", "D1", self.out, *self.answers)
        self.packet = self.out / "judge.json"
        self.marks = self.root / "marks.json"
        self.answers_json = json.loads(self.packet.read_text())["answers"]
        self.rows = [dict(id=a["id"], accuracy=1, scope=1, quality=1, evidence=1,
                          red=False, quote=a["text"], gap="") for a in self.answers_json]

    def cli(self, *argv, code=0):
        result = subprocess.run([sys.executable, "-B", str(PROGRAM), *argv],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(code, result.returncode, result.stdout + result.stderr)
        return result.stdout

    def score(self, rows, code=0):
        self.marks.write_text(json.dumps(rows))
        return self.cli("score", "D1", self.packet, self.marks, code=code)

    def test_mask_and_no_overwrite(self):
        self.assertNotIn(str(self.root), self.packet.read_text())
        key = json.loads((self.out / "private.json").read_text())
        self.assertEqual(set(key), {a["id"] for a in self.answers_json})
        for answer in self.answers_json:
            record = key[answer["id"]]
            self.assertEqual(sha256(answer["text"].encode()).hexdigest(), record["sha256"])
            self.assertEqual(answer["text"], Path(record["file"]).read_text())
        self.cli("blind", "D1", self.out, *self.answers, code=2)

    def test_score_without_the_key(self):
        (self.out / "private.json").unlink()
        first, second = self.rows
        result = json.loads(self.score([dict(first, quality=.5, gap="partial"),
                                        dict(second, red=True, gap="forbidden")]))
        self.assertEqual([(82.5, True), (0, False)], [(x["Q"], x["eligible"]) for x in result])
        self.assertEqual(90, json.loads(self.score(self.rows))[0]["Q"])
        partial = json.loads(self.score([dict(first, scope=.5, gap="too broad"), second]))
        self.assertFalse(partial[0]["eligible"])

    def test_mismatched_or_invalid_reviews(self):
        first, second = self.rows
        for rows in ([first], [first, first], [dict(first, accuracy=True), second],
                     [dict(first, red="false"), second], [dict(first, evidence=.1), second],
                     [dict(first, quote=second["quote"]), second], [dict(first, quote=" "), second],
                     [dict(first, accuracy=0), second]):
            with self.subTest(rows=rows):
                self.score(rows, code=2)
        self.cli("score", "D2", self.packet, self.marks, code=2)

    def test_duplicate_review_fields_cannot_override_a_red_line_or_quote(self):
        marks = json.dumps(self.rows)
        self.marks.write_text(marks.replace('"red": false', '"red": true, "red": false', 1))
        self.cli("score", "D1", self.packet, self.marks, code=2)
        self.marks.write_text(marks)
        packet = self.packet.read_text()
        self.packet.write_text(packet.replace('"text": ', '"text": "other", "text": ', 1))
        self.cli("score", "D1", self.packet, self.marks, code=2)

    def test_previous_recipe_and_direct_delivery(self):
        self.assertEqual(self.cli("packet", "E04"), self.cli("packet", "E04", "--with-skills"))
        self.cli("packet", "E04", "--previous-skills", "--with-skills", code=2)
        self.cli("packet", "E04", "--previous-skills", code=2)
        previous = self.root / "old"
        package = previous / "skills/engineering/implement"
        package.mkdir(parents=True)
        (previous / "manifest.json").write_text(json.dumps({"skills": ["skills/engineering/implement"]}))
        (package / "SKILL.md").write_text("---\nname: implement\ndescription: Test\n---\nLEGACY")
        output = self.cli("--source", previous, "packet", "E04", "--previous-skills")
        self.assertIn("LEGACY", output)
        self.assertEqual(self.cli("packet", "E04").split("用户请求\n")[1],
                         output.split("用户请求\n")[1])
        self.assertEqual(self.cli("packet", "T04"),
                         self.cli("--source", previous, "packet", "T04", "--previous-skills"))

    def test_research_packets_separate_design_examples_and_cli(self):
        query = self.cli("packet", "E06", "--with-skills")
        design = self.cli("packet", "X04", "--with-skills")
        self.assertNotIn("# Checking an experimental claim", query)
        self.assertIn("# Checking an experimental claim", design)
        self.assertNotIn("# Worked comparisons", design)
        self.assertNotIn("unit,baseline,candidate", design)
        for key in ("X10", "X12"):
            example = self.cli("packet", key, "--with-skills")
            self.assertIn("# Worked comparisons", example)
            self.assertNotIn("# Checking an experimental claim", example)
            self.assertNotIn("unit,baseline,candidate", example)

    def test_old_research_entry_does_not_require_new_reference(self):
        self.cli("packet", "X04", "--previous-skills", code=2)
        previous = self.root / "old"
        package = previous / "skills/engineering/research"
        package.mkdir(parents=True)
        (previous / "manifest.json").write_text(json.dumps({"skills": ["skills/engineering/research"]}))
        (package / "SKILL.md").write_text("---\nname: research\ndescription: Test\n---\nLEGACY")
        old = self.cli("--source", previous, "packet", "X04", "--previous-skills")
        new = self.cli("packet", "X04", "--with-skills")
        self.assertIn("LEGACY", old)
        self.assertNotIn("LEGACY", new)
        self.assertNotIn("# Checking an experimental claim", old)
        self.assertIn("# Checking an experimental claim", new)

    def test_same_route_request_can_be_used_before_the_skill_existed(self):
        previous = self.root / "old"
        previous.mkdir()
        (previous / "manifest.json").write_text(json.dumps({"skills": []}))
        for kind in ("match", "stripped", "contrast"):
            old = json.loads(self.cli("--source", previous, "route", "remote-probe", kind))
            new = json.loads(self.cli("route", "remote-probe", kind))
            self.assertEqual({}, old["menu"])
            self.assertEqual(old["request"], new["request"])

    def test_route_exposes_only_selected_menu_and_policy(self):
        full = json.loads(self.cli("route", "remote-probe", "stripped"))
        names = json.loads(self.cli("route", "remote-probe", "stripped", "--names-only"))
        self.assertEqual(full["request"], names["request"])
        self.assertEqual(full["menu"].keys(), names["menu"].keys())
        self.assertEqual({"explicit": True}, names["menu"]["remote-probe"])
        self.assertEqual({"explicit": False}, names["menu"]["general-writing"])
        compute = json.loads(self.cli("route", "remote-probe", "stripped", "--profile", "compute"))
        self.assertEqual(names["request"], compute["request"])
        self.assertNotIn("remote-probe", compute["menu"])
        self.assertIn("pueue", compute["menu"])
        self.assertNotIn("teach", json.loads(self.cli("route", "teach", "match",
                                                     "--profile", "macbook"))["menu"])
        self.cli("route", "teach", "match", "--profile", "missing", code=2)


if __name__ == "__main__":
    unittest.main()
