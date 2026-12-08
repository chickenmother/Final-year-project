"""Tests for tools/coverage.py - the design has to be compared with what ran.

The results table can only show measured cells, so a missing cell is invisible in it.
That is exactly how a table with no 1080p60 heavy or stress rows looked complete. The
tests pin: a clean design passes, a missing cell fails, and a waiver excuses a cell
*with a reason* rather than silently.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.coverage as coverage      # noqa: E402


def design(**overrides):
    base = {
        "placements": ["A", "B"],
        "video": ["720"],
        "loads": ["medium", "heavy"],
        "conditions": ["100 ms"],
        "include": [{"conditions": ["100 ms"]}],
        "waivers": [],
    }
    base.update(overrides)
    return base


class ExpandTests(unittest.TestCase):
    def test_a_rule_takes_every_value_of_an_omitted_axis(self):
        cells, waived = coverage.expand(design())
        self.assertEqual(len(cells), 4)          # 2 placements x 2 loads
        self.assertEqual(waived, {})

    def test_a_waiver_removes_the_cell_and_keeps_its_reason(self):
        cells, waived = coverage.expand(design(waivers=[
            {"placements": ["B"], "reason": "not applicable to B"}]))
        self.assertEqual(len(cells), 2)
        self.assertEqual(len(waived), 2)
        self.assertIn("not applicable to B", set(waived.values()))

    def test_a_waiver_without_a_reason_still_records_one(self):
        _, waived = coverage.expand(design(waivers=[{"placements": ["A"]}]))
        self.assertIn("no reason given", set(waived.values()))

    def test_a_second_include_rule_adds_cells(self):
        cells, _ = coverage.expand(design(include=[
            {"conditions": ["100 ms"]},
            {"conditions": ["100 ms"], "loads": ["medium"], "placements": ["A"]}]))
        self.assertEqual(len(cells), 4)          # the extra rule is a subset


class ReportTests(unittest.TestCase):
    def test_a_missing_cell_is_named(self):
        # measured() is patched: one of the four designed cells has no runs
        original = coverage.measured
        coverage.measured = lambda datasets: {
            ("A", "720", "medium", "100 ms"): 3,
            ("A", "720", "heavy", "100 ms"): 3,
            ("B", "720", "medium", "100 ms"): 3,
        }
        try:
            missing, lines = coverage.report(design=design(), datasets=("x",))
        finally:
            coverage.measured = original
        self.assertEqual(missing, [("B", "720", "heavy", "100 ms")])
        self.assertTrue(any("MISSING" in line for line in lines))
        self.assertTrue(any("measured: 3 of 4" in line for line in lines))

    def test_a_fully_measured_design_has_no_problems(self):
        original = coverage.measured
        coverage.measured = lambda datasets: {
            (p, "720", l, "100 ms"): 3
            for p in ("A", "B") for l in ("medium", "heavy")}
        try:
            missing, _ = coverage.report(design=design(), datasets=("x",))
        finally:
            coverage.measured = original
        self.assertEqual(missing, [])

    def test_the_real_design_expands_to_the_expected_size(self):
        cells, waived = coverage.expand(coverage.load_design())
        # 94 cells in the design: 60 grid (5 placements x 2 60 Hz videos x 3 loads x
        # 2 conditions) + 5 at 1080p30 (the rate the system shipped as its default) +
        # 24 real-link (4 server placements x 2 60 Hz videos x 3 loads) + 4 real-link
        # 1080p30 + 1 real-link client render base cell = 94. The real link is mirrored
        # cell-for-cell against the 100 ms block so the injection can be quoted as a
        # delta. Waived: 6 client-render spike, 6 client-render 100 ms and 1
        # client-render 1080p30 cell.
        self.assertEqual(len(cells) + len(waived), 94)
        self.assertEqual(len(cells), 81)
        self.assertEqual(len(waived), 13)


if __name__ == "__main__":
    unittest.main()
