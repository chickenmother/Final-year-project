"""Unit tests for Client_Z.session and z_client facade parity."""
from __future__ import annotations

import asyncio
import io
import json
import os
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from PIL import Image
import pygame
from websockets.exceptions import ConnectionClosed

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import Client_Z
import z_client
from Client_Z.decoder import DecoderState
from Client_Z.session import (
    build_input_message,
    fetch_leaderboard,
    handle_control_message,
    receiver_loop,
    run_session,
)
from Client_Z.state import ClientContext, PainterState, default_client_state
from game.settings import load_config


class _FakeWS:
    def __init__(self, incoming=(), close_on_recv=False, timeout_on_recv=False):
        self._incoming = list(incoming)
        self._idx = 0
        self.sent = []
        self.close_on_recv = close_on_recv
        self.timeout_on_recv = timeout_on_recv

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def send(self, data):
        self.sent.append(data)

    async def recv(self):
        if self.close_on_recv:
            raise ConnectionClosed(None, None)
        if self.timeout_on_recv:
            await asyncio.sleep(0.2)
        if self._idx >= len(self._incoming):
            raise ConnectionClosed(None, None)
        item = self._incoming[self._idx]
        self._idx += 1
        return item

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for item in self._incoming:
            yield item


def _tiny_jpeg_frame(tick=1, seq=1):
    buf = io.BytesIO()
    Image.new("RGB", (16, 12), (30, 60, 90)).save(buf, format="JPEG")
    return b"X" + struct.pack("!II", tick, seq) + buf.getvalue()


class ClientZFacadeTests(unittest.TestCase):
    def test_z_client_facade_reexports_client_z_symbols(self):
        self.assertIs(z_client.fetch_leaderboard, Client_Z.fetch_leaderboard)
        self.assertIs(z_client.ClientContext, Client_Z.ClientContext)
        self.assertIs(z_client.DecoderState, Client_Z.DecoderState)
        self.assertIs(z_client.PainterState, Client_Z.PainterState)
        self.assertIs(z_client.KEYMAP, Client_Z.KEYMAP)
        self.assertTrue(callable(z_client.main))


class ClientZSessionTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    async def test_fetch_leaderboard_happy_old_y_closed_timeout_and_oserror(self):
        ws_ok = _FakeWS(
            incoming=[
                "not-json",
                123,
                json.dumps({"t": "version", "leaderboard": True}),
                json.dumps({"t": "leaderboard", "rows": [{"score": 15}], "count": 1}),
            ]
        )
        rows, err, count = await fetch_leaderboard(
            top=5, timeout=1.0, connect_fn=lambda *_a, **_kw: ws_ok
        )
        self.assertEqual(rows, [{"score": 15}])
        self.assertIsNone(err)
        self.assertEqual(count, 1)

        ws_old = _FakeWS(incoming=[json.dumps({"t": "version", "y": "ws1", "leaderboard": False})])
        rows, err, _ = await fetch_leaderboard(timeout=1.0, connect_fn=lambda *_a, **_kw: ws_old)
        self.assertEqual(rows, [])
        self.assertIn("older build", err)

        ws_closed = _FakeWS(close_on_recv=True)
        rows, err, _ = await fetch_leaderboard(timeout=1.0, connect_fn=lambda *_a, **_kw: ws_closed)
        self.assertEqual(rows, [])
        self.assertIn("closed the link", err)

        ws_slow = _FakeWS(timeout_on_recv=True)
        rows, err, _ = await fetch_leaderboard(timeout=0.02, connect_fn=lambda *_a, **_kw: ws_slow)
        self.assertEqual(rows, [])
        self.assertEqual(err, "Y unavailable (TimeoutError)")

        ws_chatty = _FakeWS()
        rows, err, _ = await fetch_leaderboard(timeout=-0.01, connect_fn=lambda *_a, **_kw: ws_chatty)
        self.assertEqual(rows, [])
        self.assertIn("did not answer in time", err)

        def _fail_connect(*_a, **_kw):
            raise OSError("refused")

        rows, err, _ = await fetch_leaderboard(timeout=1.0, connect_fn=_fail_connect)
        self.assertEqual(rows, [])
        self.assertIn("Y unavailable", err)

    def test_build_input_message_periodic_and_one_shot_flags(self):
        ctx = ClientContext()
        ctx.st["e2e"] = 12.3
        ctx.st["rzy"] = 2.5
        ctx.st["want_idr"] = True
        ctx.st["decoder_changed"] = True
        ctx.st["decoder"] = "h264"
        ctx.st["cpus"] = 8
        ctx.st["build"] = "abc123"
        res = {"cpu": 0.1234, "rss": 55.0, "machine": {"busy_avg_pct": 10.0}}

        with mock.patch("Client_Z.session.is_foreground", return_value=True):
            msg = build_input_message(ctx, "w", 60, res, ping_every=12, now=99.5)
        self.assertEqual(msg["n"], 60)
        self.assertTrue(msg["focus"])
        self.assertEqual(msg["machine"], {"busy_avg_pct": 10.0})
        self.assertTrue(msg["want_idr"])
        self.assertEqual(msg["decoder"], "h264")
        self.assertEqual(msg["pts"], 99.5)

        # Second call does not resend popped one-shot flags or 1 Hz / ping extras.
        msg2 = build_input_message(ctx, "", 61, res, ping_every=12, now=99.6)
        self.assertNotIn("want_idr", msg2)
        self.assertNotIn("decoder", msg2)
        self.assertNotIn("focus", msg2)
        self.assertNotIn("pts", msg2)

    async def test_handle_control_message_and_receiver_loop(self):
        screen = pygame.display.set_mode((320, 200))
        font = pygame.font.SysFont("consolas", 16)
        ctx = ClientContext(
            screen=screen,
            font=font,
            game_config=load_config(),
            st=default_client_state(test_mode=True),
        )
        ctx.seq = 10
        ctx.sent[1] = 1.0
        dec_state = DecoderState()
        painter = PainterState()
        ws = _FakeWS()

        with mock.patch("Client_Z.session.time.monotonic", return_value=10.05):
            await handle_control_message(ctx, dec_state, painter, ws, {"t": "pong", "ts": 10.0})
        self.assertAlmostEqual(ctx.st["rzy"], 50.0, places=1)

        await handle_control_message(ctx, dec_state, painter, ws, {"t": "stride", "src": "x", "n": 2})
        self.assertEqual(dec_state.strides["x"], 2)

        await handle_control_message(
            ctx, dec_state, painter, ws, {"t": "display", "mode": "fixed", "size": [640, 360]}
        )
        self.assertEqual(ctx.display["mode"], "fixed")
        self.assertEqual(ctx.display["fixed"], (640, 360))

        await handle_control_message(ctx, dec_state, painter, ws, {"t": "render", "overdraw": 2})

        # test start with safe overlay resets counters and acks start to Y
        keep = await handle_control_message(
            ctx,
            dec_state,
            painter,
            ws,
            {
                "t": "test",
                "cmd": "start",
                "workload": "light",
                "pattern": "circle",
                "seed": 77,
                "safe": {"player": {"max_hp": 1000}},
            },
        )
        self.assertTrue(keep)
        self.assertEqual(ctx.st["test_state"], "running")
        self.assertEqual(ctx.st["run_seq0"], 11)
        ack = json.loads(ws.sent[-1])
        self.assertEqual(ack["t"], "start")
        self.assertEqual(ack["config"]["player"]["max_hp"], 1000)

        await handle_control_message(ctx, dec_state, painter, ws, {"t": "test", "cmd": "pause"})
        self.assertEqual(ctx.st["test_state"], "paused")
        await handle_control_message(ctx, dec_state, painter, ws, {"t": "test", "cmd": "resume"})
        self.assertEqual(ctx.st["test_state"], "running")
        await handle_control_message(
            ctx, dec_state, painter, ws, {"t": "test", "cmd": "pattern", "pattern": "shoot"}
        )
        self.assertEqual(ctx.st["pattern"], "shoot")

        # test_mode stays connected on game_over & stop; interactive exits
        self.assertTrue(
            await handle_control_message(
                ctx, dec_state, painter, ws, {"t": "game_over", "score": 12, "deaths": 1}
            )
        )
        self.assertTrue(
            await handle_control_message(ctx, dec_state, painter, ws, {"t": "test", "cmd": "stop"})
        )

        ctx.st["test_mode"] = False
        self.assertFalse(
            await handle_control_message(
                ctx, dec_state, painter, ws, {"t": "game_over", "score": 5, "deaths": 0}
            )
        )
        self.assertFalse(
            await handle_control_message(ctx, dec_state, painter, ws, {"t": "test", "cmd": "stop"})
        )

        # receiver_loop paints running JPEG frame and skips frame while ready in test_mode
        ctx2 = ClientContext(
            screen=screen,
            font=font,
            game_config=load_config(),
            st=default_client_state(test_mode=True),
        )
        ws_rx = _FakeWS(
            incoming=[
                _tiny_jpeg_frame(1, 1),  # ignored because test_state == "ready"
                json.dumps({"t": "test", "cmd": "start", "workload": "light"}),
                _tiny_jpeg_frame(2, 2),  # decoded and painted
            ]
        )
        info = type("Info", (), {"current_w": 1920, "current_h": 1080})()
        with mock.patch("pygame.display.Info", return_value=info):
            await receiver_loop(ctx2, ws_rx)
        self.assertEqual(ctx2.nframes, 1)

    async def test_run_session_cancels_remaining_task(self):
        ctx = ClientContext()
        ws = _FakeWS()
        cancelled = []

        async def _quick_rx(_ctx, _ws):
            return

        async def _slow_in(_ctx, _ws):
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

        with mock.patch("Client_Z.session.receiver_loop", side_effect=_quick_rx), mock.patch(
            "Client_Z.session.input_loop", side_effect=_slow_in
        ):
            await run_session(ctx, ws)
        self.assertEqual(cancelled, [True])


if __name__ == "__main__":
    unittest.main()
