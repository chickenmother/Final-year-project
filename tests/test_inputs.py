"""Tests for the shared deterministic input patterns (WS4.3)."""
import unittest

from common.inputs import pattern_keys, prune_sent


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


class PruneSentTests(unittest.TestCase):
    """The input history must be pruned by TIME, not by a count of entries.

    Counting was equivalent only while inputs kept flowing at Z_INPUT_HZ. A stalled
    stream stops the sequence and not the clock, which is exactly when the window
    matters, so the two behaviours have to differ here or the fix is untested.
    """

    def test_entries_inside_the_horizon_are_kept(self):
        sent = {1: 100.0, 2: 105.0, 3: 108.0}
        dropped = prune_sent(sent, now=110.0, horizon_s=10.0)
        self.assertEqual(dropped, 0)
        self.assertEqual(sorted(sent), [1, 2, 3])

    def test_entries_older_than_the_horizon_are_dropped_and_counted(self):
        sent = {1: 90.0, 2: 99.9, 3: 105.0}
        dropped = prune_sent(sent, now=110.0, horizon_s=10.0)
        self.assertEqual(dropped, 2)
        self.assertEqual(sorted(sent), [3])

    def test_a_stalled_stream_still_loses_its_old_entries(self):
        # 120 Hz would have kept 1200 entries (10 s); with the clock stopped for a
        # minute the count rule kept them all, the time rule drops them.
        sent = {seq: 0.0 for seq in range(1, 51)}
        dropped = prune_sent(sent, now=60.0, horizon_s=10.0)
        self.assertEqual(dropped, 50)
        self.assertEqual(sent, {})

    def test_an_empty_history_is_not_an_error(self):
        self.assertEqual(prune_sent({}, now=5.0, horizon_s=10.0), 0)


if __name__ == "__main__":
    unittest.main()
