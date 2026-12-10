"""Unit tests for Client_Z.decoder."""
from __future__ import annotations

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

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Client_Z.decoder import (
    DecoderState,
    decode_h264_frame,
    decode_jpeg_frame,
    is_tick_jump,
    present_client_state,
)
from Client_Z.state import ClientContext, PainterState
from common import config as C
from common import pipeline as P
from game.settings import load_config
from game.simulation import Game


class _FakeH264Decoder:
    instances = []
    next_frames = []

    def __init__(self, pref):
        self.pref = pref
        self.name = f"fake-{pref}"
        self.software = True
        self.resets = 0
        self.payloads = []
        _FakeH264Decoder.instances.append(self)

    def reset(self):
        self.resets += 1

    def decode(self, payload):
        self.payloads.append(payload)
        return list(_FakeH264Decoder.next_frames)


class ClientZDecoderTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_is_tick_jump_variants(self):
        self.assertFalse(is_tick_jump(None, 10, 1))
        self.assertFalse(is_tick_jump(10, 11, 1))
        self.assertFalse(is_tick_jump(10, 12, 2))
        self.assertFalse(is_tick_jump(10, 25, 0))  # irregular chain stride 0
        self.assertTrue(is_tick_jump(10, 9, 1))    # backward tick
        self.assertTrue(is_tick_jump(10, 13, 2))   # skipped past step

    def test_decode_jpeg_frame_valid_and_invalid(self):
        buf = io.BytesIO()
        Image.new("RGB", (8, 6), (20, 40, 60)).save(buf, format="JPEG")
        packet = b"X" + struct.pack("!II", 42, 99) + buf.getvalue()
        tick, seq, img, ms = decode_jpeg_frame(packet)
        self.assertEqual((tick, seq), (42, 99))
        self.assertEqual(img.get_size(), (8, 6))
        self.assertGreaterEqual(ms, 0.0)

        with self.assertRaises(Exception):
            decode_jpeg_frame(b"X" + struct.pack("!II", 1, 1) + b"corrupt-jpeg")

    async def test_decode_h264_frame_missing_drop_jump_intra_and_resync(self):
        ctx = ClientContext()
        dec_state = DecoderState()

        # Unavailable PyAV returns None cleanly.
        with mock.patch("Client_Z.decoder.H264Decoder", None):
            out = await decode_h264_frame(
                ctx, dec_state, "x", b"x\x01" + struct.pack("!II", 1, 1) + b"nal"
            )
        self.assertIsNone(out)

        _FakeH264Decoder.instances.clear()
        _FakeH264Decoder.next_frames = []

        # P-frame while need_key=True initializes decoder but drops frame.
        dropped = await decode_h264_frame(
            ctx,
            dec_state,
            "x",
            b"x\x00" + struct.pack("!II", 1, 1) + b"p-nal",
            decoder_cls=_FakeH264Decoder,
        )
        self.assertIsNone(dropped)
        self.assertEqual(ctx.st["decoder"], f"fake-{C.Z_DECODER}")
        self.assertTrue(ctx.st["decoder_changed"])
        self.assertTrue(dec_state.need_key)

        # Keyframe producing empty decode list clears need_key, resets decoder, returns None.
        empty_kf = await decode_h264_frame(
            ctx,
            dec_state,
            "x",
            b"x\x01" + struct.pack("!II", 2, 2) + b"k-nal",
            decoder_cls=_FakeH264Decoder,
        )
        self.assertIsNone(empty_kf)
        self.assertFalse(dec_state.need_key)
        self.assertEqual(dec_state.decoder.resets, 1)

        # Jump from tick 2 -> tick 10 (stride 1) flags want_idr and drops P-frame.
        dec_state.strides["x"] = 1
        jumped = await decode_h264_frame(
            ctx,
            dec_state,
            "x",
            b"x\x00" + struct.pack("!II", 10, 3) + b"p2-nal",
            decoder_cls=_FakeH264Decoder,
        )
        self.assertIsNone(jumped)
        self.assertTrue(ctx.st["want_idr"])
        self.assertTrue(dec_state.need_key)

        # Happy keyframe decode returns pygame RGB surface and records metrics.
        _FakeH264Decoder.next_frames = [Image.new("RGB", (16, 12), (10, 20, 30))]
        decoded = await decode_h264_frame(
            ctx,
            dec_state,
            "x",
            b"x\x01" + struct.pack("!II", 11, 4) + b"k2-nal",
            decoder_cls=_FakeH264Decoder,
        )
        self.assertIsNotNone(decoded)
        tick, seq, surf, _ms, src_upper = decoded
        self.assertEqual((tick, seq, src_upper), (11, 4, "X"))
        self.assertEqual(surf.get_size(), (16, 12))
        self.assertEqual(ctx.st["frame_size"], (16, 12))
        self.assertIn("copy", ctx.st)

        # Resolution change triggers resync (new decoder + want_idr + need_key).
        _FakeH264Decoder.next_frames = [Image.new("RGB", (32, 24), (40, 50, 60))]
        ctx.st["want_idr"] = False
        resized = await decode_h264_frame(
            ctx,
            dec_state,
            "x",
            b"x\x00" + struct.pack("!II", 12, 5) + b"p3-nal",
            decoder_cls=_FakeH264Decoder,
        )
        self.assertIsNotNone(resized)
        self.assertEqual(ctx.st["frame_size"], (32, 24))
        self.assertTrue(ctx.st["want_idr"])
        self.assertTrue(dec_state.need_key)
        self.assertEqual(len(_FakeH264Decoder.instances), 2)

        # Intra-refresh on "x" allows P-frame even when need_key=True and skips reset on keyframe.
        resets_before = dec_state.decoder.resets
        with mock.patch("Client_Z.decoder.C.X_INTRA_REFRESH", True):
            dec_state.need_key = True
            intra_ok = await decode_h264_frame(
                ctx,
                dec_state,
                "x",
                b"x\x01" + struct.pack("!II", 13, 6) + b"ik-nal",
                decoder_cls=_FakeH264Decoder,
            )
        self.assertIsNotNone(intra_ok)
        self.assertEqual(dec_state.decoder.resets, resets_before)

    async def test_present_client_state_renders_and_ignores_invalid(self):
        screen = pygame.display.set_mode((320, 200))
        font = pygame.font.SysFont("consolas", 16)
        ctx = ClientContext(
            screen=screen,
            font=font,
            game_config=load_config(),
            display={"mode": "fixed", "size": (320, 200), "fixed": (320, 200), "verify": 0},
        )
        dec_state = DecoderState()
        painter = PainterState()

        # Malformed state payload is tolerated cleanly.
        await present_client_state(ctx, dec_state, painter, {"t": "state"})
        self.assertIsNone(ctx.z_game)

        # Valid snapshot lazily constructs z_game and renders via paint_frame.
        g = Game("light", seed=7, config=ctx.game_config)
        g.step_a("")
        msg = json.loads(P.client_state_message(g.tick, 5, (320, 200), g.snapshot()))
        info = type("Info", (), {"current_w": 1920, "current_h": 1080})()
        with mock.patch("pygame.display.Info", return_value=info):
            await present_client_state(ctx, dec_state, painter, msg)
        self.assertIsNotNone(ctx.z_game)
        self.assertEqual(dec_state.last_seq, 5)
        self.assertEqual(ctx.nframes, 1)
        self.assertGreaterEqual(ctx.st["render"], 0.0)


if __name__ == "__main__":
    unittest.main()
