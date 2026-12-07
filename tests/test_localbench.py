"""Tests for the local-on-Z bench helpers (no pygame, no display)."""
import unittest

from tools.local_bench import fill_rates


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


if __name__ == "__main__":
    unittest.main()
