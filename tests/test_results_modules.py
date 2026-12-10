"""Facade parity and unit tests for the modular ``tools.results`` package."""
from __future__ import annotations

import importlib
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp
import common.report as report_mod
import tools.results_sheet as facade
from tools import results as pkg

registry = importlib.import_module("tools.results.registry")
collect = importlib.import_module("tools.results.collect")
render = importlib.import_module("tools.results.render")


class ResultsFacadeParityTests(unittest.TestCase):
    def test_facade_reexports_all_submodules_and_helpers(self) -> None:
        for mod in (registry, collect, render):
            for name, obj in vars(mod).items():
                if name.startswith("__") or isinstance(obj, types.ModuleType):
                    continue
                if getattr(obj, "__module__", None) != mod.__name__ and not isinstance(
                    obj, (str, int, float, tuple, dict, list, pathlib.Path)
                ):
                    continue
                self.assertTrue(
                    hasattr(facade, name), f"{name!r} missing from tools.results_sheet"
                )
                self.assertIs(
                    getattr(facade, name),
                    obj,
                    f"{name!r} on tools.results_sheet differs from {mod.__name__}",
                )
                self.assertTrue(
                    hasattr(pkg, name), f"{name!r} missing from tools.results"
                )
                self.assertIs(getattr(pkg, name), obj)
        self.assertIs(facade.cmp, cmp)
        self.assertIs(facade.report_mod, report_mod)


class ResultsHelpersTests(unittest.TestCase):
    def test_dash_and_median_edge_cases(self) -> None:
        self.assertEqual(collect.dash(None), "—")
        self.assertEqual(collect.dash(""), "—")
        self.assertEqual(collect.dash(12.345, digits=2), "12.35")
        self.assertEqual(collect.dash("n/a"), "n/a")
        self.assertIsNone(collect.median([None, None]))
        self.assertEqual(collect.median([None, 10.0, 20.0]), 15.0)

    def test_row_sort_key_and_designed_cells(self) -> None:
        cells = [
            ("All Edge", "1920x1080 @ 60 Hz", "stress (raster ×32)", "none"),
            ("All Cloud", "1280x720 @ 60 Hz", "medium", "none"),
            ("All Edge", "1280x720 @ 60 Hz", "heavy", "none"),
        ]
        ordered = sorted(cells, key=registry.row_sort_key)
        self.assertEqual(ordered[0][0], "All Cloud")
        self.assertEqual(ordered[1][2], "heavy")
        self.assertEqual(ordered[2][1], "1920x1080 @ 60 Hz")

        designed = registry.designed_cells()
        self.assertIsInstance(designed, set)
        self.assertGreater(len(designed), 0)

    def test_load_of_and_e2e_cell_thresholds(self) -> None:
        self.assertEqual(collect.load_of({}), 1)
        self.assertEqual(
            collect.load_of({"environment": {"render_overdraw": 4, "client_overdraw": 16}}),
            16,
        )
        self.assertEqual(collect.e2e_cell([]), "—")
        self.assertEqual(
            collect.e2e_cell([{"e2e": 4999.0, "censored": 2}]), "4999.0"
        )
        self.assertEqual(
            collect.e2e_cell([{"e2e": 5000.0, "censored": 2}]), "≥5000.0"
        )

    def test_region_markers_read_and_replace_paths(self) -> None:
        begin, end = render.region_markers("demo")
        self.assertEqual(begin, "<!-- generated: begin demo -->")
        self.assertEqual(end, "<!-- generated: end demo -->")

        doc = f"intro\n{begin}\nold content\n\n{end}\noutro\n"
        self.assertEqual(render.read_region(doc, "demo"), "old content")
        self.assertIsNone(render.read_region(doc, "missing"))

        updated = render.replace_region(doc, "demo", "new content")
        self.assertEqual(render.read_region(updated, "demo"), "new content")
        self.assertIn("intro", updated)
        self.assertIn("outro", updated)

        with self.assertRaises(SystemExit):
            render.replace_region(doc, "missing", "block")


if __name__ == "__main__":
    unittest.main()
