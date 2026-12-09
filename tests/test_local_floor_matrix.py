"""Tests for the local-floor matrix driver (no pygame, no display, no runs).

The driver decides what gets measured on the weakest machine, so the rules it
encodes are pinned here: the full matrix is nine configurations per repeat, the
raster load and the draw rate only travel when they apply, a crashed run is not
mistaken for a finished one, and archiving copies exactly the runs it was asked
to copy.
"""
import pathlib
import tempfile
import unittest

from tools import local_floor_matrix as matrix


class ConfigTests(unittest.TestCase):
    def test_the_full_matrix_is_nine_configurations_per_repeat(self):
        configs = matrix.build_configs(repeats=3, include_1080p=True)
        self.assertEqual(len(configs), 27)
        self.assertEqual(configs[0], ("1280x720", "medium", 1, 1))
        self.assertEqual(configs[2], ("1280x720", "medium", 32, 1))

    def test_without_1080p_only_the_720p_rows_are_built(self):
        configs = matrix.build_configs(repeats=2, include_1080p=False)
        self.assertEqual(len(configs), 6)
        self.assertTrue(all(c[0] == "1280x720" for c in configs))
        self.assertTrue(all(c[3] == 1 for c in configs))

    def test_every_repeat_carries_the_whole_set(self):
        configs = matrix.build_configs(repeats=2, include_1080p=True)
        self.assertEqual(configs[:9], configs[9:])

    def test_the_1080p_rows_cover_both_draw_rates(self):
        configs = matrix.build_configs(repeats=1, include_1080p=True)
        rates = {c[3] for c in configs if c[0] == "1920x1080"}
        self.assertEqual(rates, {1, 2})


class ArgsTests(unittest.TestCase):
    def test_the_raster_load_is_only_passed_when_it_applies(self):
        plain = matrix.bench_args(("1280x720", "medium", 1, 1))
        heavy = matrix.bench_args(("1280x720", "medium", 32, 1))
        self.assertNotIn("--overdraw", plain)
        self.assertEqual(heavy[heavy.index("--overdraw") + 1], "32")

    def test_the_draw_rate_is_only_passed_when_it_applies(self):
        plain = matrix.bench_args(("1920x1080", "medium", 1, 1))
        slow = matrix.bench_args(("1920x1080", "medium", 1, 2))
        self.assertNotIn("--present-every", plain)
        self.assertEqual(slow[slow.index("--present-every") + 1], "2")

    def test_size_workload_and_timing_always_travel(self):
        args = matrix.bench_args(("1920x1080", "heavy", 1, 1),
                                 duration=15, warmup=2)
        self.assertEqual(args[args.index("--size") + 1], "1920x1080")
        self.assertEqual(args[args.index("--workload") + 1], "heavy")
        self.assertEqual(args[args.index("--duration") + 1], "15")
        self.assertEqual(args[args.index("--warmup") + 1], "2")


class SummaryTests(unittest.TestCase):
    LINE = ("local floor 20261208-101532: draw/s=30.0 ticks/s=60.0 "
            "render p50=9.4 ms e2e p50=18.2 ms p90=21.0 ms")

    def test_a_real_line_is_parsed(self):
        summary = matrix.parse_summary(self.LINE)
        self.assertEqual(summary["id"], "20261208-101532")
        self.assertEqual(summary["draw"], "30.0")
        self.assertEqual(summary["ticks"], "60.0")
        self.assertEqual(summary["render"], "9.4")
        self.assertEqual(summary["e2e"], "18.2")
        self.assertEqual(summary["p90"], "21.0")

    def test_a_crash_line_is_not_mistaken_for_a_run(self):
        self.assertEqual(matrix.parse_summary("Traceback (most recent call last):"), {})
        self.assertEqual(matrix.parse_summary(""), {})

    def test_an_absent_render_cost_does_not_break_the_parse(self):
        line = ("local floor X: draw/s=60.0 ticks/s=60.0 render p50=None ms "
                "e2e p50=6.1 ms p90=7.0 ms")
        self.assertEqual(matrix.parse_summary(line)["render"], "None")


class ArchiveTests(unittest.TestCase):
    def test_only_the_named_reports_are_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            reports = root / "reports"
            (reports / "keep-1").mkdir(parents=True)
            (reports / "keep-1" / "keep-1.json").write_text("{}", encoding="utf-8")
            (reports / "skip-1").mkdir()
            original = matrix.REPORTS
            matrix.REPORTS = reports
            try:
                copied = matrix.archive(["keep-1"], root / "dataset")
            finally:
                matrix.REPORTS = original
            self.assertEqual(copied, ["keep-1"])
            target = root / "dataset" / "runs" / "keep-1" / "keep-1.json"
            self.assertTrue(target.exists())
            self.assertFalse((root / "dataset" / "runs" / "skip-1").exists())


class GpuMatrixHelpersTests(unittest.TestCase):
    def test_build_gpu_configs_and_bench_args(self):
        cfgs = matrix.build_gpu_configs(repeats=1, include_1080p=True, include_720p=False)
        self.assertEqual(
            cfgs,
            [
                ("1920x1080", "medium", 1, 1, "gpu", "low"),
                ("1920x1080", "medium", 16, 1, "gpu", "high"),
                ("1920x1080", "medium", 32, 1, "gpu", "ultra"),
                ("1920x1080", "medium", 64, 1, "gpu", "stress"),
            ],
        )
        args = matrix.bench_args(cfgs[1], duration=20, warmup=3)
        self.assertEqual(args[args.index("--overdraw") + 1], "16")
        self.assertEqual(args[args.index("--renderer") + 1], "gpu")
        self.assertEqual(args[args.index("--quality") + 1], "high")

        cfgs_720 = matrix.build_gpu_configs(repeats=1, include_1080p=False)
        self.assertTrue(all(c[0] == "1280x720" for c in cfgs_720))

    def test_default_archive_path_and_current_branch(self):
        self.assertEqual(matrix.default_archive_path("cpu"), matrix.DEFAULT_ARCHIVE)
        gpu_dir = matrix.default_archive_path("gpu", "PC23-148D")
        self.assertEqual(gpu_dir.name, "local_gpu_on_pc23-148d")
        self.assertTrue(bool(matrix.current_git_branch()))


if __name__ == "__main__":
    unittest.main()
