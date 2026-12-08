"""Tests for the WS4.3 campaign runner (no stack, no real waiting)."""
import json
import unittest

from common import campaign as camp


OK = "plan: x (3+20s)\nreport 20260101-120000 2026-01-01 12:00:00 duration=23.1s\n"
Z_GONE = "Y error: no End Z is connected\n"
OTHER = "Y error: no Cloud X is linked\n"


class ParsingTests(unittest.TestCase):
    def test_report_id(self):
        self.assertEqual(camp.report_id(OK), "20260101-120000")
        self.assertIsNone(camp.report_id(Z_GONE))
        self.assertIsNone(camp.report_id(""))
        self.assertEqual(camp.report_id("report 20260102-010203 ...\r\n"),
                         "20260102-010203")

    def test_needs_retry_only_for_the_z_race(self):
        self.assertTrue(camp.needs_retry(Z_GONE))
        self.assertFalse(camp.needs_retry(OTHER))
        self.assertFalse(camp.needs_retry(OK))

    def test_plan_name(self):
        self.assertEqual(camp.plan_name("tools/plans/ws4_2_x.json"), "ws4_2_x")
        self.assertEqual(camp.plan_name(r"tools\plans\ws4_2_y.json"), "ws4_2_y")


class CellTests(unittest.TestCase):
    def test_round_robin_by_repeat(self):
        items = camp.cells(["a", "b"], repeat=2)
        self.assertEqual(items, [("a", 1), ("b", 1), ("a", 2), ("b", 2)])

    def test_repeat_defaults_to_one(self):
        self.assertEqual(camp.cells(["a"], 0), [("a", 1)])

    def test_median(self):
        self.assertEqual(camp.median([3, 1, 2]), 2)
        self.assertEqual(camp.median([4, 1, 3, 2]), 2.5)
        self.assertIsNone(camp.median([]))
        self.assertIsNone(camp.median([None]))


class RunCellsTests(unittest.TestCase):
    def test_runs_every_cell_and_sleeps_before_each(self):
        slept = []
        outputs = {"a.json": OK.replace("20260101-120000", "20260101-120001"),
                   "b.json": OK.replace("20260101-120000", "20260101-120002")}
        cells = camp.run_cells(camp.cells(["a.json", "b.json"], 2),
                               lambda plan: outputs[plan], slept.append,
                               gap_s=3)
        self.assertEqual(len(cells), 4)
        self.assertTrue(all(cell["ok"] for cell in cells))
        self.assertEqual([cell["report"] for cell in cells],
                         ["20260101-120001", "20260101-120002"] * 2)
        self.assertEqual(slept, [3, 3, 3, 3])

    def test_retries_after_z_reconnect_then_succeeds(self):
        calls = []

        def run(plan):
            calls.append(plan)
            return Z_GONE if len(calls) == 1 else OK

        cells = camp.run_cells([("a.json", 1)], run, lambda _: None,
                               gap_s=0, retries=2)
        self.assertEqual(cells[0]["attempts"], 2)
        self.assertTrue(cells[0]["ok"])
        self.assertEqual(cells[0]["report"], "20260101-120000")
        self.assertEqual(len(calls), 2)

    def test_gives_up_after_the_retry_budget_and_keeps_the_note(self):
        cells = camp.run_cells([("a.json", 1)], lambda plan: Z_GONE,
                               lambda _: None, gap_s=0, retries=1)
        self.assertFalse(cells[0]["ok"])
        self.assertIsNone(cells[0]["report"])
        self.assertEqual(cells[0]["attempts"], 2)     # first + one retry
        self.assertIn("no End Z", cells[0]["note"])

    def test_other_errors_are_not_retried(self):
        calls = []
        cells = camp.run_cells([("a.json", 1)],
                               lambda plan: calls.append(plan) or OTHER,
                               lambda _: None, gap_s=0, retries=3)
        self.assertEqual(len(calls), 1)
        self.assertFalse(cells[0]["ok"])
        self.assertIn("no Cloud X", cells[0]["note"])

    def test_progress_callback_sees_every_decision(self):
        seen = []
        camp.run_cells([("a.json", 1)], lambda plan: Z_GONE,
                       lambda _: None, gap_s=0, retries=1,
                       on_progress=lambda *args: seen.append(args[3]))
        self.assertEqual(seen, ["retrying after Z reconnect", "FAILED"])

    def test_before_cell_hook_runs_after_gap_before_each_attempt(self):
        events = []

        def sleep(seconds):
            events.append(("sleep", seconds))

        def before(plan, repeat, attempt):
            events.append(("before", plan, repeat, attempt))

        calls = []

        def run(plan):
            calls.append(plan)
            events.append(("run", plan, len(calls)))
            return Z_GONE if len(calls) == 1 else OK

        cells = camp.run_cells([("a.json", 1)], run, sleep, gap_s=5, retries=1,
                               before_cell=before)
        self.assertTrue(cells[0]["ok"])
        self.assertEqual(events, [
            ("sleep", 5),
            ("before", "a.json", 1, 1),
            ("run", "a.json", 1),
            ("sleep", 5),
            ("before", "a.json", 1, 2),
            ("run", "a.json", 2),
        ])


class DrainHelperTests(unittest.TestCase):
    def test_is_link_drained(self):
        from tools.run_matrix import is_link_drained

        ok = {"linked": True, "z_connected": True, "rtt": 32.5,
              "test": {"state": "finished"}}
        self.assertTrue(is_link_drained(ok, 100.0))
        self.assertTrue(is_link_drained({**ok, "test": {"state": "idle"}}, 100.0))
        self.assertFalse(is_link_drained({**ok, "rtt": 150.0}, 100.0))
        self.assertFalse(is_link_drained({**ok, "rtt": 0.0}, 100.0))
        self.assertFalse(is_link_drained({**ok, "rtt": None}, 100.0))
        self.assertFalse(is_link_drained({**ok, "linked": False}, 100.0))
        self.assertFalse(is_link_drained({**ok, "z_connected": False}, 100.0))
        self.assertFalse(is_link_drained({**ok, "test": {"state": "running"}}, 100.0))


class ManifestTests(unittest.TestCase):
    def test_manifest_shape(self):
        cells = [{"plan": "a", "path": "a.json", "repeat": 1, "attempts": 1,
                  "report": "20260101-120000", "ok": True, "note": ""},
                 {"plan": "b", "path": "b.json", "repeat": 1, "attempts": 1,
                  "report": None, "ok": False, "note": "boom"}]
        data = camp.manifest(cells, commit="abc1234", branch="dev",
                             host="chicken-mother",
                             y_uri="ws://127.0.0.1:8002",
                             x_uri="ws://100.110.89.20:8001",
                             video={"FYP_VIDEO_FPS": "30"},
                             link={"host": "100.110.89.20", "ok": True},
                             repeat=1, gap_s=3.0,
                             comparison="logs/reports/x.md")
        self.assertEqual(data["commit"], "abc1234")
        self.assertEqual(data["reports"], ["20260101-120000"])
        self.assertFalse(data["ok"])                  # one cell failed
        self.assertEqual(data["video_freeze"], {"FYP_VIDEO_FPS": "30"})
        self.assertEqual(data["repeat"], 1)
        for key in ("started", "finished", "cells", "link", "comparison"):
            self.assertIn(key, data)

    def test_observed_video_reads_both_tiers(self):
        report = {"environment": {
            "video_applied": {"size": [1280, 720], "fps": 60, "stream_every": 1},
            "video_applied_y": {"size": [960, 540], "fps": 30, "stream_every": 2},
        }}
        self.assertEqual(camp.observed_video([report]), [
            {"tier": "x", "size": [1280, 720], "fps": 60, "stream_every": 1},
            {"tier": "y", "size": [960, 540], "fps": 30, "stream_every": 2},
        ])
        self.assertEqual(camp.observed_video([{}]), [])
        self.assertEqual(camp.observed_video(None), [])

    def test_write_manifest_creates_parents(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "m.json"
            camp.write_manifest(path, {"ok": True})
            self.assertEqual(json.loads(path.read_text())["ok"], True)


if __name__ == "__main__":
    unittest.main()
