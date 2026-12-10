"""Tests for the local-on-Z bench helpers."""
from types import SimpleNamespace
import unittest
from unittest import mock

from game import render_gpu
from tools.local_bench import (
    _poll_abort,
    build_plan_name,
    fill_rates,
    resolve_renderer_and_quality,
    run as bench_run,
)


def _samples(pairs):
    return [{"t": t, "tick": tick, "z_fps": 0.0} for t, tick in pairs]


class FillRatesTests(unittest.TestCase):
    def test_uses_the_window_not_the_absolute_tick(self):
        # 5 s window, 60 Hz; the warm-up already put the counter at 300
        samples = _samples([(0.0, 300), (1.0, 360), (2.0, 420), (5.0, 600)])
        fill_rates(samples, 5.0)
        self.assertEqual(samples[0]["ticks_per_s"], 60.0)
        self.assertEqual(samples[-1]["z_fps"], 60.0)

    def test_flags_a_machine_that_cannot_hold_the_rate(self):
        samples = _samples([(0.0, 0), (2.0, 90), (4.0, 180)])
        fill_rates(samples, 4.0)
        self.assertEqual(samples[-1]["ticks_per_s"], 45.0)

    def test_too_few_samples_is_left_alone(self):
        samples = _samples([(0.0, 10)])
        self.assertEqual(fill_rates(samples, 5.0), samples)
        self.assertEqual(fill_rates([], 5.0), [])

    def test_z_fps_counts_drawn_frames_not_ticks(self):
        # --present-every 2: the loop still ticks at 60 Hz, the player sees 30.
        # Quoting the tick rate as z_fps would have claimed a 30 Hz floor held 60.
        samples = _samples([(0.0, 300), (1.0, 360), (2.0, 420), (5.0, 600)])
        fill_rates(samples, 5.0, drawn=150)
        self.assertEqual(samples[-1]["z_fps"], 30.0)
        self.assertEqual(samples[-1]["ticks_per_s"], 60.0)

    def test_a_run_that_drew_nothing_reports_zero(self):
        samples = _samples([(0.0, 0), (2.0, 120)])
        fill_rates(samples, 2.0, drawn=0)
        self.assertEqual(samples[-1]["z_fps"], 0.0)
        self.assertEqual(samples[-1]["ticks_per_s"], 60.0)


class LocalBenchHelpersTests(unittest.TestCase):
    def test_resolve_renderer_and_quality_defaults_and_escalation(self):
        self.assertEqual(resolve_renderer_and_quality("cpu", None, 1), ("cpu", None))
        self.assertEqual(resolve_renderer_and_quality("gpu", "low", 1), ("gpu", "low"))
        self.assertEqual(resolve_renderer_and_quality("gpu", "low", 16), ("gpu", "high"))
        self.assertEqual(resolve_renderer_and_quality("gpu", "low", 32), ("gpu", "ultra"))

    def test_build_plan_name_keeps_cpu_and_tags_gpu(self):
        cpu_name = build_plan_name("HOST", "medium", "1280x720", 60, 1, "strafe", False)
        self.assertEqual(cpu_name, "local floor on HOST (medium, 1280x720, 60 Hz draw, strafe)")
        gpu_name = build_plan_name(
            "HOST", "medium", "1920x1080", 60, 32, "strafe", False, renderer="gpu", gpu_tier="ultra"
        )
        self.assertIn("GPU ultra", gpu_name)
        self.assertIn("raster x32", gpu_name)

    def test_poll_abort_stops_on_quit_or_escape(self):
        fake_quit = SimpleNamespace(
            QUIT=12, KEYDOWN=2, K_ESCAPE=27,
            event=SimpleNamespace(get=lambda: [SimpleNamespace(type=12)]),
        )
        self.assertTrue(_poll_abort(fake_quit))
        fake_esc = SimpleNamespace(
            QUIT=12, KEYDOWN=2, K_ESCAPE=27,
            event=SimpleNamespace(get=lambda: [SimpleNamespace(type=2, key=27)]),
        )
        self.assertTrue(_poll_abort(fake_esc))
        fake_ok = SimpleNamespace(
            QUIT=12, KEYDOWN=2, K_ESCAPE=27,
            event=SimpleNamespace(get=lambda: [SimpleNamespace(type=2, key=65)]),
        )
        self.assertFalse(_poll_abort(fake_ok))

    @unittest.skipUnless(render_gpu.is_available(), "OpenGL 3.3 context unavailable")
    def test_headless_gpu_run_records_renderer_metadata(self):
        captured = {}

        def capture_write(_root, report):
            captured["report"] = report
            return {}

        args = SimpleNamespace(
            workload="light", duration=0.3, warmup=0.1, pattern="strafe",
            seed=12345, size="640x360", overdraw=1, present_every=1,
            renderer="gpu", quality="low", headless=True,
        )
        with mock.patch("tools.local_bench.report_mod.write", side_effect=capture_write):
            rc = bench_run(args)
        self.assertEqual(rc, 0)
        env = captured["report"]["environment"]
        self.assertEqual(env["renderer"], "gpu")
        self.assertEqual(env["gpu_quality"], "low")
        self.assertTrue(env.get("gl_renderer"))

    def test_gpu_run_fails_fast_when_gl_unavailable(self):
        args = SimpleNamespace(
            workload="light", duration=0.3, warmup=0.1, pattern="strafe",
            seed=12345, size="640x360", overdraw=1, present_every=1,
            renderer="gpu", quality="low", headless=True,
        )
        with mock.patch.object(render_gpu, "renderer_info", side_effect=RuntimeError("glsl fail")):
            with mock.patch("tools.local_bench.report_mod.write") as writer:
                rc = bench_run(args)
        self.assertEqual(rc, 1)
        writer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
