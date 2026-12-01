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


class BarsTests(unittest.TestCase):
    """Aggregate chart geometry: bar = median, whisker = run min/max."""

    def _rows(self):
        return [
            {"placement": "all_cloud", "plan": "cloud", "n": 3, "e2e_p50": 188.1,
             "e2e_min": 186.3, "e2e_max": 199.8, "rtt_p50": 164.8,
             "mode_final": "X"},
            {"placement": "all_edge", "plan": "edge", "n": 3, "e2e_p50": 30.2,
             "e2e_min": 27.2, "e2e_max": 30.9, "rtt_p50": 135.1,
             "mode_final": "Y"},
        ]

    def test_bars_are_ordered_and_scaled(self):
        geometry = graph.bars(self._rows(), 800, 400)
        self.assertFalse(geometry["empty"])
        self.assertEqual(len(geometry["panels"]), 2)
        bars = geometry["panels"][0]["bars"]
        self.assertEqual([bar["label"] for bar in bars], ["all_cloud", "all_edge"])
        self.assertLess(bars[0]["centre"], bars[1]["centre"])
        # bigger e2e -> higher up the panel (smaller y)
        self.assertLess(bars[0]["y"], bars[1]["y"])
        self.assertGreaterEqual(geometry["panels"][0]["y_max"], 199.8)

    def test_whiskers_straddle_the_bar(self):
        cloud = graph.bars(self._rows(), 800, 400)["panels"][0]["bars"][0]
        self.assertLessEqual(cloud["high"], cloud["y"])      # max >= median
        self.assertGreaterEqual(cloud["low"], cloud["y"])    # min <= median

    def test_second_panel_is_the_pipeline_share(self):
        panel = graph.bars(self._rows(), 800, 400)["panels"][1]["bars"]
        self.assertAlmostEqual(panel[0]["value"], 188.1 - 164.8, places=2)
        self.assertIsNone(panel[1]["value"])       # All Edge pays no X<->Y leg

    def test_empty_and_missing_values(self):
        self.assertTrue(graph.bars([], 400, 200)["empty"])
        rows = [{"placement": "local", "e2e_p50": None}]
        bar = graph.bars(rows, 400, 200)["panels"][0]["bars"][0]
        self.assertIsNone(bar["value"])

    def test_client_render_row_is_priced_with_the_z_y_probe(self):
        # WS5: a render-on-Z row crosses Y<->Z, so its share must be priced with
        # rtt_zy.  Using the X<->Y probe (33.2 here) made it negative, and the
        # PNG renderer crashed on the inverted rectangle.
        rows = [
            {"placement": "all_edge", "plan": "edge", "n": 2, "e2e_p50": 19.55,
             "e2e_min": 19.0, "e2e_max": 20.1, "rtt_p50": 33.2,
             "rtt_zy_p50": 13.45, "mode_final": "Y", "crossings": 0,
             "chain": "—"},
            {"placement": "client_render", "plan": "client", "n": 2,
             "e2e_p50": 11.05, "e2e_min": 10.8, "e2e_max": 11.3,
             "rtt_p50": 33.2, "rtt_zy_p50": 3.5, "crossings": 1,
             "chain": "A,B,C→Y · D,E→Z", "render_tier": "Z"},
        ]
        panel = graph.bars(rows, 800, 400)["panels"][1]["bars"]
        self.assertIsNone(panel[0]["value"])            # All Edge pays no leg
        self.assertAlmostEqual(panel[1]["value"], 11.05 - 3.5, places=2)
        # every bar stays inside its panel
        for block in graph.bars(rows, 800, 400)["panels"]:
            for bar in block["bars"]:
                if bar.get("y") is not None:
                    self.assertLessEqual(block["top"], bar["y"])
                    self.assertLessEqual(bar["y"], block["bottom"])

    def test_a_negative_share_is_skipped_not_drawn(self):
        # An inflated probe (X<->Y much larger than e2e) must not produce a bar:
        # the old code computed a negative value and Pillow raised y1 < y0.
        rows = [{"placement": "client_render", "n": 1, "e2e_p50": 11.0,
                 "rtt_p50": 33.2, "rtt_zy_p50": None, "crossings": 1,
                 "chain": "A,B,C→Y · D,E→Z", "render_tier": "Z"}]
        bar = graph.bars(rows, 800, 400)["panels"][1]["bars"][0]
        self.assertIsNone(bar["value"])
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = graph.bars_png(rows, Path(tmp) / "ok.png")
            self.assertTrue(path.exists())

    def test_png_written(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = graph.bars_png(self._rows(), Path(tmp) / "aggregate.png",
                                  heading="test")
            self.assertTrue(path.exists())
            self.assertGreater(path.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
