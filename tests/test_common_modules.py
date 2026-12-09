"""Facade parity and edge-case tests for modular ``common`` packages."""
from __future__ import annotations

import importlib
import json
import pathlib
import sys
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as compare_pkg
import common.pipeline as pipeline_pkg
import common.testplan as testplan_pkg

_COMPARE_SUBS = (
    importlib.import_module("common.compare.validity"),
    importlib.import_module("common.compare.metrics"),
    importlib.import_module("common.compare.render"),
)
_TESTPLAN_SUBS = (
    importlib.import_module("common.testplan.video"),
    importlib.import_module("common.testplan.stats"),
    importlib.import_module("common.testplan.model"),
)
_PIPELINE_SUBS = (
    importlib.import_module("common.pipeline.chain"),
    importlib.import_module("common.pipeline.stats"),
    importlib.import_module("common.pipeline.wire"),
)


def _assert_facade_parity(test: unittest.TestCase, facade, submodules) -> None:
    for mod in submodules:
        for name, obj in vars(mod).items():
            if name.startswith("__") or isinstance(obj, types.ModuleType):
                continue
            if getattr(obj, "__module__", None) != mod.__name__ and not isinstance(
                obj, (str, int, float, bytes, tuple, dict, list)
            ):
                continue
            test.assertTrue(
                hasattr(facade, name),
                f"{name!r} missing from {facade.__name__}",
            )
            test.assertIs(
                getattr(facade, name),
                obj,
                f"{name!r} on {facade.__name__} differs from {mod.__name__}",
            )


class CommonFacadeParityTests(unittest.TestCase):
    def test_compare_facade_reexports(self) -> None:
        _assert_facade_parity(self, compare_pkg, _COMPARE_SUBS)

    def test_testplan_facade_reexports(self) -> None:
        _assert_facade_parity(self, testplan_pkg, _TESTPLAN_SUBS)

    def test_pipeline_facade_reexports(self) -> None:
        _assert_facade_parity(self, pipeline_pkg, _PIPELINE_SUBS)


class CommonSubmoduleEdgeTests(unittest.TestCase):
    def test_compare_load_error_and_write_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = pathlib.Path(tmp) / "list.json"
            bad.write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertRaises(ValueError):
                compare_pkg.load(bad)

            rows = [
                {
                    "id": "r1",
                    "placement": "all_cloud",
                    "chain": "—",
                    "e2e_p50": 42.0,
                    "e2e_p90": 50.0,
                    "rtt_p50": 20.0,
                    "x_fps": 60.0,
                    "y_fps": 0.0,
                    "z_fps": 60.0,
                    "valid": True,
                }
            ]
            md_path = pathlib.Path(tmp) / "out" / "table.md"
            csv_path = pathlib.Path(tmp) / "out" / "table.csv"
            paths = compare_pkg.write_outputs(rows, md_path, csv_path)
            self.assertTrue(pathlib.Path(paths["markdown"]).is_file())
            self.assertTrue(pathlib.Path(paths["csv"]).is_file())
            self.assertIn("all_cloud", md_path.read_text(encoding="utf-8"))
            self.assertIn("42.0", csv_path.read_text(encoding="utf-8"))

    def test_testplan_video_and_stats_edge_cases(self) -> None:
        self.assertEqual(testplan_pkg.video_setting(None), {})
        self.assertEqual(
            testplan_pkg.video_setting({"size": "960 x 540", "fps": 20, "bitrate": 500_000, "gop": 30, "intra_refresh": 1}),
            {"size": [960, 540], "fps": 20, "stream_every": 3, "bitrate": 500_000, "gop": 30, "intra_refresh": True},
        )
        for bad in ("not-a-dict", {"fps": 25}, {"bitrate": 10}, {"gop": 0}, {"size": "800x600"}):
            with self.assertRaises(testplan_pkg.PlanError):
                testplan_pkg.video_setting(bad)

        self.assertIsNone(testplan_pkg.percentile([], 0.5))
        self.assertEqual(testplan_pkg.percentile([7.5], 0.9), 7.5)
        self.assertEqual(testplan_pkg.percentile([10.0, 20.0], 0.25), 12.5)

        summary = testplan_pkg.summarize(
            [
                {"rtt": True, "e2e": 10.0},
                {"rtt": float("nan"), "e2e": 20.0},
                {"paused": True, "rtt": 999.0, "e2e": 999.0},
                {"rtt": 14.0, "e2e": "bad"},
            ],
            keys=("rtt", "e2e", "missing"),
        )
        self.assertEqual(summary["rtt"]["n"], 1)
        self.assertEqual(summary["rtt"]["p50"], 14.0)
        self.assertEqual(summary["e2e"]["n"], 2)
        self.assertEqual(summary["missing"], {"n": 0})

    def test_pipeline_merge_stride_pixel_format_and_bytes(self) -> None:
        a = pipeline_pkg.ChannelStats()
        b = pipeline_pkg.ChannelStats()
        a.crossing(pipeline_pkg.STATE, 100)
        b.crossing(pipeline_pkg.PIXELS, 2048)
        b.stall(12)
        b.stage("A", 1.5)
        pipeline_pkg.merge_channels(a, b)
        snap = a.snapshot()
        self.assertEqual(snap["state_msgs"], 1)
        self.assertEqual(snap["pixel_msgs"], 1)
        self.assertEqual(snap["stalls"], 1)
        self.assertEqual(snap["stall_ticks"], [12])
        self.assertEqual(snap["stage_p50"]["A"], 1.5)

        self.assertEqual(pipeline_pkg.pixel_format(raw=True), "raw")
        self.assertEqual(pipeline_pkg.pixel_format(raw=False, quality=85), "jpeg85")
        self.assertEqual(pipeline_pkg.pixel_format(raw=False, quality=None), "jpeg")
        self.assertEqual(json.loads(pipeline_pkg.stride_message("x", 2)), {"t": "stride", "src": "x", "n": 2})
        self.assertEqual(pipeline_pkg.bytes_per_tick("state", 1024, 0), 0.0)
        self.assertEqual(pipeline_pkg.bytes_per_tick("state", 1024, 60), 60.0)


if __name__ == "__main__":
    unittest.main()
