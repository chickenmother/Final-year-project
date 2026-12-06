"""Tests for common/machine.py - the machine-wide load record.

The point of this module is to let a reader judge whether another program could
explain an odd run, so the tests pin four things: the fields exist and are
bounded, the peaks are kept (not just the last sample), method names stay wired,
and a platform without the Windows API degrades to None instead of raising.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.machine as machine


class SamplerTests(unittest.TestCase):
    def test_summary_carries_the_expected_fields(self):
        sampler = machine.MachineSampler()
        sampler.sample()
        out = sampler.summary()
        for key in ("busy_avg_pct", "busy_peak_pct", "ram_used_mb",
                    "ram_total_mb", "ram_used_pct", "top", "samples", "cpus"):
            self.assertIn(key, out)
        self.assertGreaterEqual(out["cpus"], 1)
        self.assertEqual(out["samples"], 1)

    def test_busy_is_a_percentage_when_available(self):
        sampler = machine.MachineSampler()
        for _ in range(3):
            view = sampler.sample()
            if view["busy_pct"] is not None:
                self.assertGreaterEqual(view["busy_pct"], 0.0)
                self.assertLessEqual(view["busy_pct"], 100.0)
        out = sampler.summary()
        if out["busy_avg_pct"] is not None:
            self.assertGreaterEqual(out["busy_peak_pct"], out["busy_avg_pct"])

    def test_top_is_at_most_three_and_sorted(self):
        sampler = machine.MachineSampler()
        sampler._top_peak = {"chrome.exe": 0.4, "Code.exe": 1.2, "a.exe": 0.9,
                             "b.exe": 0.1}
        top = sampler.summary()["top"]
        self.assertLessEqual(len(top), 3)
        cores = [entry[1] for entry in top]
        self.assertEqual(cores, sorted(cores, reverse=True))
        self.assertEqual(top[0][0], "Code.exe")

    def test_reset_clears_the_accumulated_view(self):
        sampler = machine.MachineSampler()
        sampler.sample()
        sampler._top_peak["x.exe"] = 1.0
        sampler.reset()
        self.assertEqual(sampler.samples, 0)
        self.assertEqual(sampler._top_peak, {})
        self.assertEqual(sampler._busy, [])

    def test_a_platform_without_the_api_reports_none_and_does_not_raise(self):
        original = (machine.read_times, machine.read_processes, machine.read_memory)
        machine.read_times = lambda: None
        machine.read_processes = lambda: None
        machine.read_memory = lambda: (None, None)
        try:
            sampler = machine.MachineSampler()
            sampler.sample()
            out = sampler.summary()
            self.assertIsNone(out["busy_avg_pct"])
            self.assertIsNone(out["ram_used_mb"])
            self.assertEqual(out["top"], [])
            self.assertEqual(out["samples"], 1)
        finally:
            (machine.read_times, machine.read_processes,
             machine.read_memory) = original

    def test_no_raw_handle_leaks_into_the_summary(self):
        # the summary is serialised into every report: it must be plain JSON types
        import json
        sampler = machine.MachineSampler()
        sampler.sample()
        json.dumps(sampler.summary())


if __name__ == "__main__":
    unittest.main()
