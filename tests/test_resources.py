"""WS5 G: per-tier resource sampling, and the hardware-decoder path.

The numbers these tests pin are the ones the report quotes: CPU is always
available, memory is Windows-only and must degrade to ``None`` elsewhere, and a
hardware decoder name that this build/driver cannot open must fall back to
software rather than stop the client.
"""
import unittest

from common.resources import ResourceSampler
from common.video import H264Decoder, H264Encoder


class SamplerTests(unittest.TestCase):
    def test_cpu_is_measured_and_monotonic(self):
        sampler = ResourceSampler()
        work = sum(range(200000))                # burn a little CPU
        first = sampler.sample()
        second = sampler.sample()
        self.assertGreaterEqual(first["cpu_s"], 0.0)
        self.assertGreaterEqual(second["cpu_s"], first["cpu_s"])
        self.assertGreaterEqual(first["cpu_avg"], 0.0)
        self.assertGreaterEqual(first["cpu_peak"], 0.0)
        self.assertTrue(work >= 0)

    def test_memory_is_optional_not_fatal(self):
        view = ResourceSampler().sample()
        self.assertIn("rss_mb", view)
        if view["rss_mb"] is not None:           # Windows: a plausible footprint
            self.assertGreater(view["rss_mb"], 1.0)
            self.assertLess(view["rss_mb"], 20000.0)

    def test_summary_carries_the_peaks(self):
        sampler = ResourceSampler()
        sampler.sample()
        out = sampler.summary()
        self.assertIn("cpu_peak", out)
        self.assertIn("rss_peak", out)
        self.assertGreaterEqual(out["cpu_peak"], out["cpu_avg"] if out["cpu_avg"] else 0.0)

    def test_reset_rebases_the_average(self):
        # The fix for a real bug: a long-lived tier diluted a 60 s run to 0.6 %,
        # so every tier re-bases at test start and the average covers the run.
        import time as _time
        sampler = ResourceSampler()
        deadline = _time.process_time() + 0.05      # burn a measurable amount
        while _time.process_time() < deadline:
            pass
        before = sampler.sample()
        self.assertGreater(before["cpu_s"], 0.0)
        sampler.reset()
        after = sampler.sample()
        self.assertEqual(after["cpu_s"], 0.0)
        self.assertEqual(after["cpu_avg"], 0.0)
        self.assertEqual(after["cpu_peak"], 0.0)

    def test_zero_elapsed_does_not_divide_by_zero(self):
        stuck = [100.0]

        def clock():
            return stuck[0]

        sampler = ResourceSampler(clock=clock)
        view = sampler.sample()                   # same instant: wall == 0
        self.assertEqual(view["cpu_avg"], 0.0)


class DecoderTests(unittest.TestCase):
    def _stream(self):
        """A handful of real H.264 packets, so the decode path is exercised."""
        if H264Encoder is None:                  # pragma: no cover
            self.skipTest("PyAV not installed")
        import pygame
        pygame.init()
        encoder = H264Encoder((128, 72), 30, bitrate=200_000, gop=10)
        surface = pygame.Surface((128, 72))
        surface.fill((20, 40, 60))
        packets = encoder.encode_surface(surface)
        pygame.quit()
        self.assertTrue(packets, "encoder produced no packets")
        return [payload for payload, _key in packets]

    def test_software_decoder_round_trips(self):
        decoder = H264Decoder()
        self.assertEqual(decoder.name, "h264")
        self.assertTrue(decoder.software)
        frames = []
        for payload in self._stream():
            frames.extend(decoder.decode(payload))
        self.assertTrue(frames, "software decoder produced no frames")
        self.assertEqual(frames[-1].size, (128, 72))

    def test_hardware_name_falls_back_to_software(self):
        # A decoder this build or machine cannot open must not raise: the client
        # has to keep working (a hardware decoder is an optimisation).
        decoder = H264Decoder("no_such_decoder")
        self.assertEqual(decoder.name, "h264")
        self.assertTrue(decoder.software)

    def test_hardware_decoder_if_available_decodes(self):
        if H264Encoder is None:                  # pragma: no cover
            self.skipTest("PyAV not installed")
        decoder = H264Decoder("h264_qsv")        # Intel Quick Sync, if present
        if not decoder.software:                 # a machine that really has it
            frames = []
            for payload in self._stream():
                frames.extend(decoder.decode(payload))
            # Either it decodes, or it demoted itself and still returns frames
            self.assertTrue(frames or decoder.software)


class PanelCellsTests(unittest.TestCase):
    """The panel's CPU/RSS cells and the progress bar (WS5 G)."""

    def test_cpu_and_rss_cells_name_all_three_tiers(self):
        from tools.panel_model import cpu_cell, rss_cell
        state = {"x_stats": {"cpu_avg": 0.85, "rss_mb": 84.0},
                 "cpu_y": 0.05, "rss_y": 67.0,
                 "z_stats": {"cpu": 0.69, "rss": 81.0}}
        self.assertEqual(cpu_cell(state), "85 / 5 / 69 %")
        self.assertEqual(rss_cell(state), "84 / 67 / 81 MB")
        self.assertEqual(cpu_cell({}), "- / - / - %")
        self.assertEqual(rss_cell({}), "- / - / - MB")

    def test_paused_run_keeps_its_elapsed_time(self):
        from tools.panel_model import progress
        running = {"test": {"state": "running", "duration_s": 60.0,
                            "elapsed_s": 12.5, "remaining_s": 47.5,
                            "progress": 0.208}}
        paused = {"test": {"state": "paused", "duration_s": 60.0,
                           "elapsed_s": 12.5, "remaining_s": 47.5,
                           "progress": 0.208}}
        a, b = progress(running), progress(paused)
        self.assertEqual(a["progress"], b["progress"])
        self.assertEqual(a["elapsed_s"], b["elapsed_s"])
        self.assertIn("paused", b["label"])


if __name__ == "__main__":
    unittest.main()
