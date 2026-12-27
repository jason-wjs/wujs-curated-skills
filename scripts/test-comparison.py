"""Check evidence arithmetic with invented units and no external data or compute."""
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

PROGRAM = Path(__file__).resolve().parents[1] / "skills/engineering/research/scripts/check_comparison.py"
HEADER = "unit,baseline,candidate\n"


class Comparison(unittest.TestCase):
    def test_published_csv_example(self):
        guide = PROGRAM.with_name("README.md").read_text()
        rows = re.search(r"<<'CSV'\n(.*?)\nCSV\n", guide, re.S)[1]
        result = self.call(rows, header="")
        self.assertEqual(3, result["paired"]["units"])
        self.assertEqual(.02, result["paired"]["mean_delta"])
        self.assertEqual([-.16, .09], result["all_units_delta_bounds"])

    def call(self, rows, kind="rate", code=0, header=HEADER):
        p = subprocess.run([sys.executable, "-I", "-B", str(PROGRAM), kind],
                           input=header + rows, text=True, capture_output=True, timeout=5)
        self.assertEqual(code, p.returncode, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertNotIn("private-id", p.stdout + p.stderr)
        if code == 0:
            return json.loads(p.stdout)
        self.assertIn("usage:", p.stderr)
        self.assertFalse(p.stdout)

    def test_different_populations_and_overlapping_pairs(self):
        result = self.call("p,.9,\nq,.4,.3\nr,.1,.2\ns,,1\n")
        self.assertEqual(4, result["units"])
        self.assertEqual(3, result["candidate"]["observed"])
        self.assertEqual(3, result["baseline"]["observed"])
        self.assertEqual(2, result["paired"]["units"])
        self.assertAlmostEqual(0, result["paired"]["mean_delta"])
        low, high = result["all_units_delta_bounds"]
        self.assertAlmostEqual(-.225, low)
        self.assertAlmostEqual(.275, high)

    def test_missing_seed_and_sign_reversal(self):
        result = self.call("a,.5,.51\nb,.6,.61\nc,.7,.71\nd,.8,.81\ne,.6,\n")
        self.assertAlmostEqual(.01, result["paired"]["mean_delta"])
        self.assertAlmostEqual(-.112, result["all_units_delta_bounds"][0])
        self.assertAlmostEqual(.088, result["all_units_delta_bounds"][1])

    def test_equal_decimal_means_do_not_report_a_false_positive_delta(self):
        result = self.call("a,.5,.51\nb,.6,.61\nc,.7,.71\nd,.8,.81\ne,.6,.56\n")
        self.assertEqual(0, result["paired"]["mean_delta"])
        self.assertEqual([0, 0], result["all_units_delta_bounds"])

    def test_cancellation_is_independent_of_row_order(self):
        units = ["a,0,1", "b,0,1e-30", "c,1,0", "d,1e-30,0"]
        for order in (units, units[::-1], sorted(units, key=lambda s: s[2:])):
            result = self.call("\n".join(order))
            self.assertEqual(0, result["paired"]["mean_delta"])
            self.assertEqual([0, 0], result["all_units_delta_bounds"])

    def test_malformed_or_unrepresentable_numbers_cannot_silently_become_results(self):
        for value in ("0_1", "1_", "_0", "1e-400", "1e300000"):
            with self.subTest(value=value):
                self.call(f"private-id,0,{value}", code=2)
        self.call("private-id,0,1e400", "latency-ms", code=2)
        self.call("private-id,0,5e-324\nother,0,0\nlast,0,0\n", code=2)

    def test_unobserved_both_sides_is_still_an_eligible_unit(self):
        result = self.call("a,1,0\nb,,\n")
        self.assertEqual(2, result["units"])
        self.assertEqual([-1, 0], result["all_units_delta_bounds"])

    def test_no_pairs_is_not_zero(self):
        result = self.call("a,.4,\nb,,.3\n")
        self.assertIsNone(result["paired"]["mean_delta"])
        self.assertEqual(0, result["paired"]["units"])
        self.assertLess(result["all_units_delta_bounds"][0], 0)
        self.assertGreater(result["all_units_delta_bounds"][1], 0)
        empty = self.call("a,,\n")
        self.assertIsNone(empty["baseline"]["mean"])
        self.assertEqual([-1, 1], empty["all_units_delta_bounds"])

    def test_nearest_rank_uses_raw_values_and_counts_missing(self):
        rows = "".join(f"u{i},{3 if i < 500 else 17},{12 if i < 999 else ''}\n" for i in range(1000))
        result = self.call(rows, "latency-ms")
        self.assertEqual(17, result["baseline"]["observed_p95_nearest_rank"])
        self.assertEqual(12, result["candidate"]["observed_p95_nearest_rank"])
        self.assertEqual(999, result["paired"]["units"])
        self.assertNotIn("all_units_delta_bounds", result)
        edge = "".join(f"{i},{int(i > 18)},\n" for i in range(20))
        self.assertEqual(0, self.call(edge, "latency-ms")["baseline"]["observed_p95_nearest_rank"])

    def test_identical_segment_percentiles_allow_different_pooled_results(self):
        def p95(values):
            rows = "".join(f"{i},{x},\n" for i, x in enumerate(values))
            return self.call(rows, "latency-ms")["baseline"]["observed_p95_nearest_rank"]
        first = [4] * 200
        low = [4] * 569 + [16] * 31
        high = [16] * 570 + [32] * 30
        self.assertEqual((4, 16, 16), tuple(map(p95, (first, low, high))))
        self.assertEqual(4, p95(first + low))
        self.assertEqual(16, p95(first + high))

    def test_bad_inputs_rejected_without_echoing_data(self):
        for rows in ("", "private-id,0,1\nprivate-id,1,1", "a,1,2", "a,1,-.5", "a,NaN,0",
                     "a,inf,1", "a,0,1,2", ",0,1", "a,1", 'a,1,"unfinished', " a,1,1"):
            with self.subTest(rows=rows):
                self.call(rows, code=2)
        self.call("a,0,1", header="unit,candidate,baseline\n", code=2)
        self.call("a,-1,1", "latency-ms", code=2)
        self.call("a,0,1", "percentage", code=2)


if __name__ == "__main__":
    unittest.main()
