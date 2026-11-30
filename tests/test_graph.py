"""Tests for the per-run graphs (``common/graph.py``).

The geometry is pure, so these run without a display; the PNG test only needs
Pillow (already a dependency on every tier).
"""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from common import graph


def samples():
    return [
        {"t": 0.0, "e2e": 20.0, "rtt": 4.0, "x_fps": 60.0, "y_fps": 60.0,
         "z_fps": 59.0},
        {"t": 1.0, "e2e": 40.0, "rtt": None, "x_fps": 58.0, "y_fps": 60.0,
         "z_fps": 60.0},
        {"t": 2.0, "e2e": 30.0, "rtt": 6.0, "x_fps": 59.0, "y_fps": 61.0,
         "z_fps": 60.0},
    ]


class SeriesTests(unittest.TestCase):
    def test_series_keeps_t_and_skips_missing_values(self):
        out = graph.series(samples(), ("e2e", "rtt", "nope"))
        self.assertEqual([t for t, _v in out["e2e"]], [0.0, 1.0, 2.0])
        self.assertEqual([t for t, _v in out["rtt"]], [0.0, 2.0])
        self.assertEqual(out["nope"], [])

    def test_series_ignores_bad_samples(self):
        out = graph.series([None, {"t": "x", "e2e": 1}, {"t": 1, "e2e": "y"},
                            {"t": 2, "e2e": 5}], ("e2e",))
        self.assertEqual(out["e2e"], [(2.0, 5.0)])

    def test_nice_max_rounds_up(self):
        self.assertEqual(graph._nice_max(0, 10.0), 10.0)
        self.assertEqual(graph._nice_max(12, 10.0), 15.0)
        self.assertEqual(graph._nice_max(61, 10.0), 80.0)
        self.assertEqual(graph._nice_max(40, 10.0), 40.0)
        self.assertGreaterEqual(graph._nice_max(23, 10.0), 23)

    def test_x_ticks_use_a_readable_step(self):
        geometry = graph.scale(samples(), 400, 240)      # 0..2 s
        self.assertEqual([tick["label"] for tick in geometry["x_ticks"]],
                         ["0s", "1s", "2s"])
        long_run = [{"t": 0, "e2e": 1}, {"t": 8.11, "e2e": 1}]
        labels = [tick["label"] for tick in
                  graph.scale(long_run, 400, 240)["x_ticks"]]
        self.assertEqual(labels, ["0s", "2s", "4s", "6s", "8s"])


class ScaleTests(unittest.TestCase):
    def test_empty_report_has_panels_but_no_points(self):
        geometry = graph.scale([], 400, 200)
        self.assertTrue(geometry["empty"])
        self.assertEqual(len(geometry["panels"]), 2)
        self.assertEqual(geometry["events"], [])
        for block in geometry["panels"]:
            self.assertEqual(block["series"], [])
            self.assertGreaterEqual(block["y_max"], 10.0)

    def test_points_are_inside_the_plot_and_monotonic(self):
        geometry = graph.scale(samples(), 400, 240)
        self.assertFalse(geometry["empty"])
        latency = geometry["panels"][0]
        e2e = next(entry for entry in latency["series"]
                   if entry["key"] == "e2e")
        xs = [x for x, _y in e2e["points"]]
        self.assertEqual(xs, sorted(xs))
        for x, y in e2e["points"]:
            self.assertGreaterEqual(x, geometry["left"])
            self.assertLessEqual(x, geometry["right"])
            self.assertGreaterEqual(y, latency["top"] - 0.01)
            self.assertLessEqual(y, latency["bottom"] + 0.01)
        # the axis rounds up to a readable number at or above the 40 ms peak
        self.assertEqual(latency["y_max"], 40.0)
        peak_y = min(y for _x, y in e2e["points"])
        self.assertAlmostEqual(peak_y, latency["top"], places=6)

    def test_series_without_values_are_not_legended(self):
        geometry = graph.scale(samples(), 400, 240)
        keys = [entry["key"] for entry in geometry["panels"][1]["series"]]
        self.assertEqual(keys, ["x_fps", "y_fps", "z_fps"])
        self.assertEqual(geometry["panels"][0]["series"][0]["key"], "e2e")

    def test_events_land_on_the_time_axis(self):
        events = [{"at_s": 1.0, "kind": "delay", "value": 100},
                  {"at_s": 99.0, "kind": "mode", "value": "edge"},
                  {"kind": "pause"}]
        geometry = graph.scale(samples(), 400, 240, events)
        self.assertEqual(len(geometry["events"]), 1)
        marker = geometry["events"][0]
        self.assertEqual(marker["kind"], "delay")
        self.assertEqual(marker["color"], graph.EVENT_COLOURS["delay"])
        tick = next(item for item in geometry["x_ticks"]
                    if abs(item["t"] - 1.0) < 1e-9)
        self.assertAlmostEqual(marker["x"], tick["x"], places=6)

    def test_small_canvas_does_not_break(self):
        geometry = graph.scale(samples(), 10, 10)
        self.assertGreaterEqual(geometry["width"], 160)
        self.assertGreaterEqual(geometry["height"], 110)


class PngTests(unittest.TestCase):
    def test_png_is_written_with_the_requested_size(self):
        report = {"id": "20261126-151214", "samples": samples(),
                  "events": [{"at_s": 1.0, "kind": "delay", "value": 80}],
                  "plan": {"name": "demo", "workload": "light",
                           "placement": "custom"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run" / "graph.png"
            written = graph.png(report, path, width=640, height=300)
            self.assertEqual(written, path)
            with Image.open(path) as image:
                self.assertEqual(image.size, (640, 300))
                self.assertEqual(image.mode, "RGB")

    def test_png_survives_an_empty_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.png"
            graph.png({}, path, width=320, height=180)
            self.assertTrue(path.is_file())


if __name__ == "__main__":
    unittest.main()
