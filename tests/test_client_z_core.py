"""Unit tests for Client_Z.state and Client_Z.display."""
from __future__ import annotations

import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Client_Z.display import (
    apply_display,
    format_overlay_text,
    idle_loop,
    paint_frame,
    paint_ready_screen,
    pump_events,
)
from Client_Z.session import _handle_test_control
from Client_Z.state import (
    KEYMAP,
    ClientContext,
    PainterState,
    apply_display_policy,
    default_client_state,
    default_display_state,
    is_foreground,
    record_frame_latency,
    sample_resources,
)


class _DummyRes:
    def __init__(self):
        self.calls = 0

    def sample(self):
        self.calls += 1
        return {"cpu_avg": 0.25, "rss_mb": 42.0}


class _DummyMachine:
    def __init__(self):
        self.samples = 0

    def sample(self):
        self.samples += 1

    def summary(self):
        return {"busy_avg_pct": 12.0}


class _LogWriter:
    def __init__(self):
        self.rows = []

    def writerow(self, row):
        self.rows.append(row)


class _LogFile(io.StringIO):
    def __init__(self):
        super().__init__()
        self.flushed = 0

    def flush(self):
        self.flushed += 1
        super().flush()


class ClientZStateTests(unittest.TestCase):
    def test_defaults_keymap_and_context_isolation(self):
        self.assertEqual([k for k, _ in KEYMAP], ["w", "a", "s", "d", " "])
        s1 = default_client_state(test_mode=True)
        s2 = default_client_state(test_mode=False)
        self.assertTrue(s1["test_mode"])
        self.assertFalse(s2["test_mode"])
        d1 = default_display_state((800, 600))
        self.assertEqual(d1["size"], (800, 600))

        c1 = ClientContext()
        c2 = ClientContext()
        c1.st["score"] = 99
        self.assertEqual(c2.st["score"], 0)

    def test_sample_resources_throttled_at_quarter_second(self):
        res = _DummyRes()
        mach = _DummyMachine()
        ctx = ClientContext(resources=res, machine_sampler=mach)

        first = sample_resources(ctx, now=1.0)
        self.assertEqual(res.calls, 1)
        self.assertEqual(mach.samples, 1)
        self.assertEqual(first["cpu"], 0.25)

        cached = sample_resources(ctx, now=1.1)
        self.assertIs(cached, first)
        self.assertEqual(res.calls, 1)

        second = sample_resources(ctx, now=1.3)
        self.assertEqual(res.calls, 2)
        self.assertEqual(mach.samples, 2)
        self.assertEqual(second["machine"], {"busy_avg_pct": 12.0})

    def test_is_foreground_exception_safe(self):
        ctx = ClientContext()
        with mock.patch("pygame.display.get_wm_info", side_effect=RuntimeError("no wm")):
            self.assertIsNone(is_foreground(ctx))

    def test_apply_display_policy_variants(self):
        disp = default_display_state((1280, 720))
        apply_display_policy(disp, {"mode": "FIXED", "size": ["800", 600]})
        self.assertEqual(disp["mode"], "fixed")
        self.assertEqual(disp["fixed"], (800, 600))
        self.assertIsNone(disp["size"])

        # Bad fixed size keeps previous fixed size.
        apply_display_policy(disp, {"mode": "fixed", "size": ["bad"]})
        self.assertEqual(disp["fixed"], (800, 600))

        # Unknown mode falls back to auto.
        apply_display_policy(disp, {"mode": "bogus"})
        self.assertEqual(disp["mode"], "auto")

    def test_record_frame_latency_ema_csv_and_censoring(self):
        writer = _LogWriter()
        ctx = ClientContext(log=writer)
        ctx.sent[10] = 5.0
        ctx.st["rzy"] = 4.2
        ctx.st["run_seq0"] = 10

        # First frame for seq 10 initializes e2e directly and logs row.
        record_frame_latency(ctx, 10, tick=1, codec="h264", src="X", cost_ms=1.5, first=1, now=5.020)
        self.assertAlmostEqual(ctx.st["e2e"], 20.0, places=3)
        self.assertAlmostEqual(ctx.st["e2e_raw"], 20.0, places=3)
        self.assertEqual(len(writer.rows), 1)

        # Duplicate first=0 for same seq logs without modifying EMA.
        record_frame_latency(ctx, 10, tick=2, codec="h264", src="X", cost_ms=1.5, first=0, now=5.100)
        self.assertAlmostEqual(ctx.st["e2e"], 20.0, places=3)
        self.assertEqual(len(writer.rows), 2)

        # Unmapped recent seq increments censored; stale seq (< run_seq0) does not.
        record_frame_latency(ctx, 11, tick=3, codec="h264", src="X", cost_ms=1.5, first=1, now=5.2)
        self.assertEqual(ctx.st["censored"], 1)
        record_frame_latency(ctx, 5, tick=4, codec="h264", src="X", cost_ms=1.5, first=1, now=5.3)
        self.assertEqual(ctx.st["censored"], 1)


class ClientZDisplayTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_format_overlay_text_variants(self):
        st = default_client_state(test_mode=False)
        st["e2e"] = 18.4
        st["rzy"] = 3.1
        self.assertIn("CLOUD X (H.264)", format_overlay_text(st, "X", "h264", 1.2))
        self.assertIn("EDGE Y (JPEG)", format_overlay_text(st, "Y", "jpeg", 1.2))
        self.assertIn("CLIENT RENDER (state)", format_overlay_text(st, "Z", "state", 2.3))

        st["test_mode"] = True
        st["test_state"] = "running"
        st["test_t0"] = 10.0
        txt = format_overlay_text(st, "X", "h264", 1.0, now=14.5)
        self.assertTrue(txt.startswith("TEST RUNNING"))
        self.assertIn("4.5s", txt)

    def test_apply_display_resizes_and_counts_verify(self):
        screen = pygame.display.set_mode((640, 360))
        ctx = ClientContext(
            screen=screen,
            display={"mode": "auto", "size": (640, 360), "fixed": (640, 360), "verify": 0},
        )
        info = type("Info", (), {"current_w": 1920, "current_h": 1080})()
        with mock.patch("pygame.display.Info", return_value=info), mock.patch(
            "Client_Z.display.ensure_visible"
        ) as ev:
            target_same = apply_display(ctx, (640, 360))
            self.assertEqual(target_same, (640, 360))
            self.assertEqual(ctx.display["verify"], 0)

            target_big = apply_display(ctx, (1920, 1080))
            self.assertEqual(target_big, (1920, 1080))
            self.assertEqual(ctx.display["verify"], 5)
            ev.assert_called()

            # Same size ticks down verify counter once per frame.
            apply_display(ctx, (1920, 1080))
            self.assertEqual(ctx.display["verify"], 4)

    def test_pump_events_interactive_and_test_mode(self):
        screen = pygame.display.set_mode((320, 200))
        ctx = ClientContext(screen=screen, st=default_client_state(test_mode=True))
        events = [
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE}),
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE}),
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_F11}),
        ]
        with mock.patch("pygame.event.get", return_value=events), mock.patch(
            "Client_Z.display.ensure_visible"
        ) as ev:
            self.assertTrue(pump_events(ctx))
            self.assertFalse(ctx.st["pause_requested"])
            self.assertFalse(ctx.pending_space)
            ev.assert_called_once()

        ctx.st["test_mode"] = False
        events2 = [
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_ESCAPE}),
            pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE}),
            pygame.event.Event(pygame.QUIT, {}),
        ]
        with mock.patch("pygame.event.get", return_value=events2):
            self.assertFalse(pump_events(ctx))
            self.assertTrue(ctx.st["pause_requested"])
            self.assertTrue(ctx.pending_space)
            self.assertFalse(ctx.running)

    def test_paint_frame_renders_hud_and_flushes_every_30(self):
        screen = pygame.display.set_mode((320, 200))
        font = pygame.font.SysFont("consolas", 16)
        log_file = _LogFile()
        writer = _LogWriter()
        ctx = ClientContext(
            screen=screen,
            font=font,
            log_f=log_file,
            log=writer,
            st=default_client_state(test_mode=False),
        )
        ctx.sent[1] = 1.0
        painter = PainterState()
        img = pygame.Surface((320, 200))
        for idx in range(30):
            ctx.sent[idx + 1] = 1.0
            paint_frame(ctx, painter, img, idx + 1, idx + 1, "jpeg", "X", 1.0, 1)
        self.assertEqual(ctx.nframes, 30)
        self.assertEqual(log_file.flushed, 1)
        self.assertEqual(len(writer.rows), 30)
        self.assertIn("present", ctx.st)
        self.assertIsNotNone(ctx.last_frame)

    async def test_idle_loop_exits_when_not_running(self):
        screen = pygame.display.set_mode((320, 200))
        font = pygame.font.SysFont("consolas", 16)
        ctx = ClientContext(screen=screen, font=font, last_frame=pygame.Surface((320, 200)))

        def _stop_on_second_call(_ctx):
            _ctx.running = False
            return False

        with mock.patch("Client_Z.display.pump_events", side_effect=_stop_on_second_call):
            await idle_loop(ctx, "waiting")
        self.assertFalse(ctx.running)


class ClientZWindowRecoveryTests(unittest.TestCase):
    def test_apply_display_recovers_collapsed_window_at_same_size(self):
        screen = pygame.display.set_mode((1280, 720))
        ctx = ClientContext(
            screen=screen,
            stay_on_top=True,
            display={
                "mode": "auto",
                "size": (1280, 720),
                "fixed": (1280, 720),
                "verify": 0,
                "needs_repair": False,
                "last_health_check": 0.0,
            },
        )
        with mock.patch("Client_Z.display.desktop_size", return_value=(1920, 1080)), \
                mock.patch("Client_Z.display.window_needs_repair", return_value=True), \
                mock.patch("Client_Z.display.ensure_visible") as ev, \
                mock.patch("Client_Z.display.keep_on_top") as kot:
            target = apply_display(ctx, (1280, 720), now=5.0)
        self.assertEqual(target, (1280, 720))
        self.assertFalse(ctx.display["needs_repair"])
        self.assertEqual(ev.call_count, 2)
        kot.assert_called_with(True)

    def test_apply_display_prefers_desktop_size_over_stale_sdl_info(self):
        screen = pygame.display.set_mode((640, 360))
        ctx = ClientContext(
            screen=screen,
            display={
                "mode": "fit",
                "size": (640, 360),
                "fixed": (640, 360),
                "verify": 0,
                "needs_repair": False,
                "last_health_check": 100.0,
            },
        )
        stale_info = type("Info", (), {"current_w": 640, "current_h": 360})()
        with mock.patch("pygame.display.Info", return_value=stale_info), \
                mock.patch("Client_Z.display.desktop_size", return_value=(1920, 1080)), \
                mock.patch("Client_Z.display.ensure_visible"):
            target = apply_display(ctx, (1280, 720), now=100.1)
        self.assertEqual(target, (1280, 720))

    def test_pump_events_flags_expose_and_restore_for_repair(self):
        screen = pygame.display.set_mode((320, 200))
        ctx = ClientContext(screen=screen, st=default_client_state(test_mode=True))
        self.assertFalse(ctx.display["needs_repair"])
        ev_type = getattr(pygame, "WINDOWRESTORED", None) or getattr(pygame, "VIDEOEXPOSE", None)
        if ev_type is not None:
            with mock.patch("pygame.event.get", return_value=[pygame.event.Event(ev_type, {})]):
                self.assertTrue(pump_events(ctx))
            self.assertTrue(ctx.display["needs_repair"])

    def test_paint_ready_screen_and_test_start_verify(self):
        pygame.font.init()
        screen = pygame.display.set_mode((320, 200))
        font = pygame.font.SysFont("consolas", 16)
        ctx = ClientContext(screen=screen, font=font, st=default_client_state(test_mode=True))
        paint_ready_screen(ctx)
        ctx.font = None
        paint_ready_screen(ctx)
        ctx.screen = None
        paint_ready_screen(ctx)  # safe no-op

        async def _send_noop(_msg):
            return None

        ws = type("WS", (), {"send": staticmethod(_send_noop)})()
        import asyncio
        from Client_Z.decoder import DecoderState
        ctx.screen = screen
        dec = DecoderState()
        asyncio.run(_handle_test_control(ctx, dec, ws, {"t": "test", "cmd": "start"}))
        self.assertEqual(ctx.display["verify"], 5)
        self.assertTrue(ctx.display["needs_repair"])


if __name__ == "__main__":
    unittest.main()
