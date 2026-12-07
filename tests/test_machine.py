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
            sampler = machine.MachineSampler(gpu_reader=lambda: None)
            sampler.sample()
            out = sampler.summary()
            self.assertIsNone(out["busy_avg_pct"])
            self.assertIsNone(out["ram_used_mb"])
            self.assertIsNone(out["gpu"])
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


class GpuTests(unittest.TestCase):
    """The GPU record exists to *show* the accelerator's role, so it is pinned:
    it parses nvidia-smi, keeps peaks rather than the last sample, is rate
    limited so it cannot perturb the box it measures, and is ``None`` (not an
    error) where there is no card."""

    ONE = {"name": "FakeGPU", "util_pct": 10.0, "encoder_pct": 40.0,
           "decoder_pct": 0.0, "mem_used_mb": 100.0, "mem_total_mb": 1000.0}
    TWO = {"name": "FakeGPU", "util_pct": 70.0, "encoder_pct": 60.0,
           "decoder_pct": 0.0, "mem_used_mb": 120.0, "mem_total_mb": 1000.0}

    def test_summary_keeps_average_and_peak(self):
        seen = iter([self.ONE, self.TWO])
        sampler = machine.MachineSampler(gpu_reader=lambda: next(seen, None),
                                         gpu_every_s=0.0)
        sampler.sample()
        sampler.sample()
        gpu = sampler.summary()["gpu"]
        self.assertEqual(gpu["name"], "FakeGPU")
        self.assertEqual(gpu["util_avg_pct"], 40.0)
        self.assertEqual(gpu["util_peak_pct"], 70.0)
        self.assertEqual(gpu["encoder_avg_pct"], 50.0)
        self.assertEqual(gpu["encoder_peak_pct"], 60.0)
        self.assertEqual(gpu["mem_used_mb"], 120)
        self.assertEqual(gpu["samples"], 2)

    def test_no_card_reports_none_rather_than_failing(self):
        sampler = machine.MachineSampler(gpu_reader=lambda: None)
        sampler.sample()
        self.assertIsNone(sampler.summary()["gpu"])

    def test_reads_are_rate_limited_so_the_sampler_does_not_load_the_box(self):
        clock, calls = [0.0], []

        def reader():
            calls.append(clock[0])
            return dict(self.ONE)

        sampler = machine.MachineSampler(clock=lambda: clock[0],
                                         gpu_reader=reader, gpu_every_s=2.0)
        sampler.sample()                # first: read immediately
        clock[0] = 1.0
        sampler.sample()                # too soon: no read
        clock[0] = 2.5
        sampler.sample()                # 2.5 s after the first: read again
        self.assertEqual(len(calls), 2)
        self.assertEqual(sampler.summary()["gpu"]["samples"], 2)

    def test_parse_gpu_reads_the_csv_line(self):
        out = machine._parse_gpu("NVIDIA GeForce RTX 2070 SUPER, 4, 62, 0, 1817, 8192")
        self.assertEqual(out["name"], "NVIDIA GeForce RTX 2070 SUPER")
        self.assertEqual(out["util_pct"], 4.0)
        self.assertEqual(out["encoder_pct"], 62.0)
        self.assertEqual(out["mem_total_mb"], 8192.0)

    def test_parse_gpu_tolerates_na_counters_and_junk(self):
        out = machine._parse_gpu("GPU, [N/A], [N/A], 0, 100, 8192")
        self.assertIsNone(out["encoder_pct"])
        self.assertEqual(out["decoder_pct"], 0.0)
        self.assertIsNone(machine._parse_gpu(""))
        self.assertIsNone(machine._parse_gpu("only a name"))


if __name__ == "__main__":
    unittest.main()
