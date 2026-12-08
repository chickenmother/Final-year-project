"""Tests for tools/make_tiers.py - the tier split must be a partition.

The 2026-12-06 session lost a cell to `$gridOrder[0..10]`: eleven plans, so the
twelfth fell into a step that never ran. These tests pin the property that would have
caught it - every plan in exactly one tier - and each way it can be violated.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.make_tiers as tiers      # noqa: E402


class PartitionTests(unittest.TestCase):
    ORDER = ["a", "b", "c", "d"]

    def test_a_clean_split_has_no_problems(self):
        self.assertEqual(tiers.partition_problems({"t1": ["a", "b"], "t2": ["c", "d"]},
                                                  self.ORDER), [])

    def test_a_plan_in_no_tier_is_reported(self):
        # exactly today's bug: a slice of eleven where there were twelve
        problems = tiers.partition_problems({"t1": ["a", "b", "c"]}, self.ORDER)
        self.assertTrue(any("d is in grid_order.txt but in no tier" in p
                            for p in problems), problems)
        self.assertTrue(any("cover 3 of 4" in p for p in problems), problems)

    def test_a_plan_in_two_tiers_is_reported(self):
        problems = tiers.partition_problems({"t1": ["a", "b"], "t2": ["b", "c", "d"]},
                                            self.ORDER)
        self.assertTrue(any("more than one tier" in p for p in problems), problems)

    def test_a_plan_that_does_not_exist_is_reported(self):
        problems = tiers.partition_problems({"t1": ["a", "b", "c", "d", "zzz"]},
                                            self.ORDER)
        self.assertTrue(any("zzz" in p and "not in grid_order.txt" in p
                            for p in problems), problems)

    def test_an_empty_tier_is_reported(self):
        problems = tiers.partition_problems({"t1": ["a", "b", "c", "d"], "t2": []},
                                            self.ORDER)
        self.assertTrue(any("empty" in p for p in problems), problems)

    def test_the_real_grid_partitions_cleanly(self):
        order = tiers.read_order()
        self.assertGreater(len(order), 30)
        self.assertEqual(tiers.partition_problems(tiers.build(order), order), [])

    def test_the_boundaries_cover_the_whole_list(self):
        order = tiers.read_order()
        built = tiers.build(order)
        self.assertEqual(sum(len(plans) for plans in built.values()), len(order))


if __name__ == "__main__":
    unittest.main()
