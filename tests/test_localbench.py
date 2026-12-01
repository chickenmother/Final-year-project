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


if __name__ == "__main__":
    unittest.main()
