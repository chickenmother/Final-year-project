"""Tests for tools/make_grid_plans.py — the plan files for the rest of the grid.

The point of these plans is that a cell is *one* file with the right six fields
(placement, video, workload, load, condition, duration). A wrong field there is a
wrong measurement three hours later, so each axis is checked in isolation.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.make_grid_plans as mg


class GridPlanTests(unittest.TestCase):
    def test_every_cell_is_unique(self):
        self.assertEqual(len(mg.MISSING), len(set(mg.MISSING)))

    def test_no_cell_is_a_client_render_spike(self):
        # client render never crosses the injected leg: a spike variant would
        # duplicate its medium row
        for placement, _video, _load, condition in mg.MISSING:
            if placement == "client_render":
                self.assertNotEqual(condition, "spike")

    def test_offload_c_is_a_custom_table_with_the_render_on_y(self):
        plan = mg.plan_for("offload_c", "720p60", "medium", "100ms")
        self.assertEqual(plan["placement"], "custom")
        self.assertEqual(plan["placement_tasks"], mg.TASKS_OFFLOAD_C)
        self.assertEqual(plan["placement_tasks"]["D"], "Y")

    def test_client_render_has_no_encoder_and_no_delay_event(self):
        plan = mg.plan_for("client_render", "1080p60", "medium", "100ms")
        self.assertEqual(plan["placement"], "client_render")
        self.assertEqual(plan["events"], [])
        self.assertIn("y_video", plan)
        self.assertNotIn("x_video", plan)

    def test_a_spike_carries_a_hold_and_a_baseline_does_not(self):
        base = mg.plan_for("all_edge", "720p60", "medium", "100ms")
        spike = mg.plan_for("all_edge", "720p60", "medium", "spike")
        self.assertEqual(base["events"][0]["delay_ms"], 100)
        self.assertNotIn("hold_s", base["events"][0])
        self.assertEqual(spike["events"][0]["delay_ms"], 300)
        self.assertEqual(spike["events"][0]["hold_s"], 5)

    def test_stress_is_x32_and_keeps_the_workload_medium(self):
        plan = mg.plan_for("all_cloud", "1080p60", "stress", "100ms")
        self.assertEqual(plan["render_overdraw"], 32)
        self.assertEqual(plan["workload"], "medium")
        self.assertEqual(plan["x_video"]["size"], "1920x1080")

    def test_every_plan_is_one_protocol(self):
        for cell in mg.MISSING:
            plan = mg.plan_for(*cell)
            self.assertEqual((plan["warmup_s"], plan["duration_s"]), (5, 60), cell)
            self.assertTrue(plan["name"].startswith("Grid - "), cell)

    def test_filenames_are_unique_and_stable(self):
        names = [mg.filename(*cell) for cell in mg.MISSING]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(mg.filename("all_cloud", "720p60", "heavy", "100ms"),
                         "grid_all_cloud_720p60_heavy_100ms.json")


if __name__ == "__main__":
    unittest.main()
