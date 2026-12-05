"""Tests for tools/tier_costs.py — the "who pays" table.

The trap this table has to avoid: a viewer's per-frame cost is decode + copy +
present, while a pattern with no codec costs render + present. Summing all four
stages would double-count `z_render` (which a viewer reports too) and make a
streaming client look more expensive than the tier that actually renders.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.tier_costs as tc


def fake(size="1280x720", placement="all_edge", **stages):
    summary = {"cpu_x": {"p50": 0.0}, "cpu_y": {"p50": 0.9},
               "cpu_z": {"p50": 0.68}, "rss_x": {"p50": 87.0},
               "rss_y": {"p50": 96.0}, "rss_z": {"p50": 110.0}}
    for key in ("z_decode", "copy", "present", "z_render"):
        summary[key] = {"p50": None}
    summary.update({k: {"p50": v} for k, v in stages.items()})
    return {"plan": {"name": size, "placement": placement},
            "summary": summary,
            "environment": {"task_stats": {"render": {"Y": {"p50": 0.6}},
                                           "encode": {"Y": {"p50": 4.7}}}}}


class CellCostTests(unittest.TestCase):
    def test_a_viewer_pays_decode_copy_and_present(self):
        runs = [fake(z_decode=4.8, copy=1.1, present=1.4, z_render=1.7)]
        cost = tc.cell_costs(runs)
        self.assertEqual(cost["z_parts"], ("z_decode", "copy", "present"))
        self.assertAlmostEqual(cost["z_frame"], 7.3)   # render 1.7 not counted

    def test_a_client_render_cell_pays_render_and_present(self):
        runs = [fake(placement="client_render", present=1.1, z_render=0.8)]
        cost = tc.cell_costs(runs)
        self.assertEqual(cost["z_parts"], ("z_render", "present"))
        self.assertAlmostEqual(cost["z_frame"], 1.9)

    def test_total_cores_sums_only_the_present_tiers(self):
        runs = [fake(), fake()]                       # cpu_x is 0.0, not None
        cost = tc.cell_costs(runs)
        self.assertAlmostEqual(cost["total"], 1.58)
        self.assertEqual(cost["n"], 2)

    def test_absent_metrics_become_an_em_dash(self):
        report = fake()
        report["summary"]["cpu_x"] = {"p50": None}
        cost = tc.cell_costs([report])
        self.assertAlmostEqual(cost["total"], 1.58)
        self.assertEqual(tc._fmt(None), "—")


if __name__ == "__main__":
    unittest.main()
