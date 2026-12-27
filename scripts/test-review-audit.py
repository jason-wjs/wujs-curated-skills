#!/usr/bin/env python3
"""Black-box checks of the bundled, offline literature audit."""
import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills/writing/literature-review"
AUDIT = SKILL / "scripts/audit_review.py"
HEADER = (SKILL / "assets/source-ledger.csv").read_text().splitlines()[0]
ROW = dict(source_id="s1", bib_key="known", title="Demo", year="2024",
           url="https://example.org/a", claims_supported="Device A",
           evidence_location="Table 2", disclosure_status="reported")


class ReviewAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tex = self.root / "main.tex"
        self.tex.write_text(r"\cite{known}", encoding="utf-8")
        (self.root / "a.bib").write_text("@article{known,title={Demo}}\n"
                                         "@article{other,title={Other}}\n")
        self.path = self.root / "source-ledger.csv"

    def run_audit(self, code, *args):
        result = subprocess.run([sys.executable, "-B", str(AUDIT), str(self.root), *args],
                                capture_output=True, text=True)
        self.assertEqual(code, result.returncode, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def ledger(self, *rows):
        with self.path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=HEADER.split(","))
            writer.writeheader()
            writer.writerows(rows)

    def test_empty_or_unrelated_ledger_is_not_coverage(self):
        for rows in ([], [dict(ROW, bib_key="other")]):
            self.ledger(*rows)
            self.assertIn("missing from valid ledger rows: known", self.run_audit(1))

    def test_absent_ledger_is_optional_only_for_a_draft(self):
        self.assertIn("WARNING: source ledger not found", self.run_audit(0))
        self.assertIn("ERROR: source ledger not found", self.run_audit(1, "--require-ledger"))
        self.assertIn("ERROR:", self.run_audit(1, "--ledger", str(self.path)))

    def test_multiple_claims_and_uncited_bibliography(self):
        self.ledger(ROW, dict(ROW, claims_supported="Device B", evidence_location="p.7"))
        out = self.run_audit(0, "--require-ledger")
        self.assertIn("uncited bibliography keys: other", out)
        self.assertIn("Covered citation keys: 1/1", out)

    def test_invalid_row_cannot_provide_coverage(self):
        for field, value in [("evidence_location", " "), ("claims_supported", "TBD"),
                             ("source_id", ""), ("disclosure_status", "unconfirmed"),
                             ("bib_key", "unknown")]:
            with self.subTest(field=field):
                self.ledger(dict(ROW, **{field: value}))
                out = self.run_audit(1, "--require-ledger")
                self.assertIn("missing from valid ledger rows: known", out)
                self.assertIn("source-ledger.csv:2", out)

    def test_bad_csv_reports_an_error_without_crashing(self):
        for data in ("bib_key\nknown\n", HEADER + "\ns1,known\n",
                     HEADER + ",title\n", HEADER + '\n"unclosed\n',
                     HEADER + "\n" + "," * 16):
            self.path.write_text(data)
            self.assertIn("ERROR:", self.run_audit(1))

    def test_multi_key_notes_comments_and_build_outputs(self):
        self.tex.write_text("\\citep*[see][p.4] {known,\n other} % \\cite{no}\n"
                            "\\textcite{known} 80\\% % \\cite{skip}\n")
        (self.root / "build").mkdir()
        (self.root / "build/old.tex").write_text(r"\cite{stale}")
        self.ledger(ROW)
        self.assertIn("missing from valid ledger rows: other", self.run_audit(1))
        self.ledger(ROW, dict(ROW, source_id="s2", bib_key="other"))
        self.assertIn("Covered citation keys: 2/2", self.run_audit(0, "--require-ledger"))

    def test_explicit_path_and_research_convention(self):
        self.ledger(ROW)
        extra = self.root / "research/source-ledger.csv"
        extra.parent.mkdir()
        self.path.rename(extra)
        self.ledger()
        self.run_audit(0, "--require-ledger")
        self.run_audit(1, "--ledger", str(self.path))

    def test_full_review_needs_recognized_citations(self):
        self.tex.write_text(r"\customcitation{known}")
        self.ledger(ROW)
        self.assertIn("no recognized citation keys", self.run_audit(1, "--require-ledger"))
        self.tex.write_text(r"\autocite{known} \footcite{other}")
        self.assertIn("missing from valid ledger rows: other", self.run_audit(1))

    def test_missing_bibliography_key_is_still_an_error(self):
        self.tex.write_text(r"\cite{missing}")
        self.assertIn("missing from bibliography: missing", self.run_audit(1))


if __name__ == "__main__":
    unittest.main()
