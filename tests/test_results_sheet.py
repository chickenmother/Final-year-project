"""Tests for tools/results_sheet.py — the document's data sheets.

The generator decides what enters an average, so its rules are worth pinning:
an identical-frame load row must be excluded when the load was not applied, a
legacy run must not be averaged with another legacy run, and a missing field must
read as an em dash rather than a zero.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.results_sheet as rs


def fake_report(rid="20260101-000000", placement="all_edge", overdraw=1,
                client_overdraw=1, z_render=0.8, x_render=None, y_render=0.6,
                events=(), video="1280x720", fps=60):
    env = {"render_overdraw": overdraw, "client_overdraw": client_overdraw,
           "video_applied_y": {"size": [1280, 720], "fps": fps} if video else None,
           "channels": {}, "task_stats": {"render": {"Y": {"p50": y_render}}}}
    if x_render is not None:
        env["task_stats"]["render"]["X"] = {"p50": x_render}
    return {
        "id": rid, "date": "2026-01-01", "time": "00:00:00",
        "plan": {"name": "cell name", "placement": placement,
                 "warmup_s": 5.0, "duration_s": 20.0, "events": list(events)},
        "summary": {"e2e_raw": {"p50": 12.0, "p90": 14.0, "max": 20.0},
                    "z_render": {"p50": z_render}, "present": {"p50": 1.0},
                    "z_decode": {"p50": 4.5}, "copy": {"p50": 1.1},
                    "rtt": {"p50": 100.0}, "rtt_zy": {"p50": 4.0},
                    "z_fps": {"p50": 60.0}, "cpu_x": {"p50": 0.1},
                    "cpu_y": {"p50": 0.9}, "cpu_z": {"p50": 0.6},
                    "rss_x": {"p50": 80.0}, "rss_y": {"p50": 90.0},
                    "rss_z": {"p50": 100.0}},
        "environment": env,
    }


def entry(report, dataset="render_load", commit="abc123"):
    row = {"e2e_p50": 12.0, "rtt_p50": 100.0, "rtt_zy_p50": 4.0,
           "z_fps": 60.0, "valid": True, "invalid_reason": "",
           "plan": report["plan"]["name"], "placement": report["plan"]["placement"],
           "cpu_x": 0.1, "cpu_y": 0.9, "cpu_z": 0.6,
           "rss_x": 80.0, "rss_y": 90.0, "rss_z": 100.0,
           "z_render": 0.8, "present": 1.0, "copy": 1.1, "z_decode_p50": 4.5,
           "stalls": 0, "render_tier": None, "ticks_per_s": None}
    return {"dataset": dataset, "commit": commit, "report": report, "row": row,
            "pattern": rs.pattern_of(report, dataset)}


class FormattingTests(unittest.TestCase):
    def test_missing_field_is_an_em_dash_not_a_zero(self):
        self.assertEqual(rs.dash(None), "\u2014")
        self.assertEqual(rs.dash(""), "\u2014")
        self.assertEqual(rs.dash(1.234, 1), "1.2")

    def test_injection_reads_the_delay_events(self):
        report = fake_report(events=[{"kind": "delay", "delay_ms": 300,
                                      "at_s": 25, "hold_s": 5}])
        self.assertEqual(rs.injection(report), "300 ms @ 25s for 5s")
        self.assertEqual(rs.injection(fake_report()), "none")

    def test_resolution_comes_from_what_was_applied(self):
        self.assertEqual(rs.resolution(fake_report()), "1280x720@60Hz")
        self.assertEqual(rs.resolution(fake_report(video=None)), "\u2014")

    def test_pattern_names(self):
        self.assertEqual(rs.pattern_of(fake_report(placement="all_edge")), "all_edge")
        offload_c = fake_report(placement="custom")
        offload_c["plan"]["placement_tasks"] = dict(rs.OFFLOAD_C_TASKS)
        self.assertEqual(rs.pattern_of(offload_c), "offload_c")
        other = fake_report(placement="custom")
        other["plan"]["placement_tasks"] = {"A": "X", "B": "Y"}
        self.assertEqual(rs.pattern_of(other), "custom")
        self.assertEqual(rs.pattern_of(fake_report(placement=""), "local_floor"),
                         "local")


class LoadAppliedTests(unittest.TestCase):
    def test_a_run_without_load_is_always_fine(self):
        self.assertTrue(rs.load_applied(fake_report(overdraw=1)))

    def test_client_row_needs_z_render_to_scale(self):
        loaded = fake_report(placement="client_render", client_overdraw=32,
                             z_render=9.5)
        self.assertTrue(rs.load_applied(loaded))
        stale = fake_report(placement="client_render", client_overdraw=32,
                            z_render=1.4)
        self.assertFalse(rs.load_applied(stale))

    def test_server_row_needs_the_renderer_to_scale(self):
        self.assertTrue(rs.load_applied(fake_report(overdraw=32, x_render=9.0)))
        self.assertFalse(rs.load_applied(fake_report(overdraw=32, x_render=0.55)))


class SheetTests(unittest.TestCase):
    def test_a_stale_load_row_is_excluded_but_still_listed(self):
        good = entry(fake_report("20260101-000001", placement="client_render",
                                 client_overdraw=32, z_render=9.5))
        stale = entry(fake_report("20260101-000002", placement="client_render",
                                  client_overdraw=32, z_render=1.4))
        text = "\n".join(rs.sheet_lines("client_render", "client render",
                                        [good, stale]))
        self.assertIn("1 run(s) excluded", text)
        self.assertIn("20260101-000001", text)      # still listed in the run table
        self.assertIn("20260101-000002", text)
        self.assertIn("load not applied", text)

    def test_the_sheet_carries_the_required_columns(self):
        text = "\n".join(rs.sheet_lines("all_edge", "All Edge",
                                        [entry(fake_report())]))
        for column in ("res@Hz", "overdraw Y/Z", "injection", "rtt xy", "rtt yz",
                       "e2e − n·rtt", "Z fps", "CPU cores X/Y/Z",
                       "machine % X/Y/Z", "wire"):
            self.assertIn(column, text, column)

    def test_legacy_runs_are_not_averaged_together(self):
        a = entry(fake_report("20260101-000001", placement="legacy"),
                  dataset="legacy_fallback")
        b = entry(fake_report("20260101-000002", placement="legacy"),
                  dataset="legacy_fallback")
        text = "\n".join(rs.sheet_lines("legacy", "Legacy", [a, b]))
        cells = text.split("**Runs")[0]
        # two rows of n=1, not one row of n=2: they differ by threshold, not repeat
        self.assertEqual(cells.count("| legacy_fallback |"), 2)
        self.assertNotIn("| 2 |", cells)


class RegionTests(unittest.TestCase):
    def test_replace_and_read_round_trip(self):
        begin, end = rs.region_markers("provenance")
        text = f"head\n{begin}\nold\n{end}\ntail\n"
        new = rs.replace_region(text, "provenance", "new")
        self.assertEqual(rs.read_region(new, "provenance"), "new")
        self.assertTrue(new.startswith("head\n"))
        self.assertTrue(new.endswith("tail\n"))

    def test_write_then_check_on_a_document_copy(self):
        # Exercises main() end to end against the real archive, in a temp file.
        import contextlib
        import io
        import tempfile
        begin_p, end_p = rs.region_markers("provenance")
        begin_s, end_s = rs.region_markers("sheets")
        begin_r, end_r = rs.region_markers("recheck")
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "tests_result.md"
            doc.write_text(f"# t\n\n{begin_p}\n{end_p}\n\nmid\n\n"
                           f"{begin_s}\n{end_s}\n\nbetween\n\n"
                           f"{begin_r}\n{end_r}\n\ntail\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rs.main(["--write", "--out", str(doc)]), 0)
                self.assertEqual(rs.main(["--check", "--out", str(doc)]), 0)
            written = doc.read_text(encoding="utf-8")
            self.assertIn("| dataset | commit | runs | patterns |", written)
            self.assertTrue(written.endswith("tail\n"))
            # a hand edit inside a generated region must fail the check
            doc.write_text(written.replace("| dataset | commit | runs | patterns |",
                                           "| hand edit |", 1), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rs.main(["--check", "--out", str(doc)]), 1)


    def test_resources_table_reports_the_codec_and_whether_x_renders(self):
        report = fake_report()
        report["summary"]["x_fps"] = {"p50": 0.0}
        report["environment"]["resources"] = {
            "x": {"logical_cpus": 12}, "y": {"logical_cpus": 16},
            "z": {"logical_cpus": 8, "decoder": "h264_qsv"}}
        text = "\n".join(rs.sheet_resources([entry(report)]))
        self.assertIn("— / h264_qsv", text)   # Y does not name its encoder
        self.assertIn("| 0 |", text)          # x_fps 0 = X idle, the fallback moved


if __name__ == "__main__":
    unittest.main()

