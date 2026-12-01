"""Tests for the shared deterministic input patterns (WS4.3)."""
import unittest

from common.inputs import pattern_keys


class PatternTests(unittest.TestCase):
    def test_strafe_alternates_every_two_seconds(self):
        self.assertEqual(pattern_keys("strafe", 0.0), "d")
        self.assertEqual(pattern_keys("strafe", 1.9), "d")
        self.assertEqual(pattern_keys("strafe", 2.0), "a")
        self.assertEqual(pattern_keys("strafe", 4.0), "d")

    def test_idle_and_unknown_are_empty(self):
        self.assertEqual(pattern_keys("idle", 12.3), "")
        self.assertEqual(pattern_keys("nonsense", 1.0), "")
        self.assertEqual(pattern_keys("", 0.0), "")

    def test_circle_and_figure8_cycle(self):
        self.assertEqual([pattern_keys("circle", 2.0 * i) for i in range(4)],
                         ["d", "s", "a", "w"])
        self.assertEqual(pattern_keys("figure8", 0.0), "d")
        self.assertEqual(pattern_keys("figure8", 1.5), "dw")
        self.assertEqual(pattern_keys("figure8", 1.5 * 7), "sd")

    def test_shoot_fires_in_bursts(self):
        self.assertIn(" ", pattern_keys("shoot", 0.0))
        self.assertNotIn(" ", pattern_keys("shoot", 0.30))
        # direction flips every 3 s, independent of the firing window
        self.assertEqual(pattern_keys("shoot", 3.0).replace(" ", ""), "a")

    def test_deterministic_for_the_same_elapsed(self):
        for elapsed in (0.0, 1.7, 5.5, 31.25):
            self.assertEqual(pattern_keys("figure8", elapsed),
                             pattern_keys("figure8", elapsed))


if __name__ == "__main__":
    unittest.main()
