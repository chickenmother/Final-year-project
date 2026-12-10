"""Unit tests for Edge_Y.stream and Edge_Y.chain."""
from __future__ import annotations

import asyncio
import collections
import io
import json
import struct
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import config as C
from common.pipeline import Chain, FlowGate
from Edge_Y.chain import (
    apply_stage,
    chain_tick,
    forward_chain,
    on_chain_game_over,
    run_chain,
)
from Edge_Y.state import GatewayContext
from Edge_Y.stream import (
    apply_y_video,
    broadcast_y_jpeg,
    offload_pixels,
    pixels_image,
    render_and_stream_fallback,
    stream_frame,
    update_mode,
)
from Edge_Y.transport import DelayLine, send_to_z


def _slot(h264=False):
    return {
        "queue": collections.deque(),
        "ev": asyncio.Event(),
        "h264": h264,
        "ctl": collections.deque(),
    }


def _tiny_jpeg(color=(12, 34, 56)):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buf, format="JPEG")
    return buf.getvalue()


class _FakeEncoder:
    name = "fake-h264"

    def __init__(self, fail_encode=False):
        self.fail_encode = fail_encode
        self.keyframes_forced = 0
        self.closed = False
        self.surface_calls = 0
        self.image_calls = 0

    def force_keyframe(self):
        self.keyframes_forced += 1

    def encode_surface(self, surface):
        self.surface_calls += 1
        if self.fail_encode:
            raise RuntimeError("surface encode boom")
        return [(b"nal-surface", True)]

    def encode(self, image):
        self.image_calls += 1
        if self.fail_encode:
            raise RuntimeError("image encode boom")
        return [(b"nal-img-k", True), (b"nal-img-p", False)]

    def close(self):
        self.closed = True


class EdgeYStreamTests(unittest.TestCase):
    def test_update_mode_override_failover_and_recovery(self):
        ctx = GatewayContext()
        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up

        # Manual override to Y forces keyframe and sends stream off.
        ctx.state["mode_override"] = "Y"
        update_mode(ctx)
        self.assertEqual(ctx.state["mode"], "Y")
        self.assertTrue(ctx.y_force_key)
        self.assertEqual(json.loads(up.q.get_nowait()[1]), {"t": "stream", "on": False})

        # Manual override back to X resumes X stream.
        ctx.state["mode_override"] = "X"
        update_mode(ctx)
        self.assertEqual(ctx.state["mode"], "X")
        self.assertEqual(json.loads(up.q.get_nowait()[1]), {"t": "stream", "on": True})

        # Auto mode: consecutive high RTT checks fail over at BAD_COUNT.
        ctx.state["mode_override"] = None
        ctx.y_force_key = False
        ctx.state["rtt"] = C.HIGH_MS + 50.0
        for _ in range(C.BAD_COUNT - 1):
            update_mode(ctx)
            self.assertEqual(ctx.state["mode"], "X")
        # Intervening low RTT resets bad counter.
        ctx.state["rtt"] = C.HIGH_MS - 1.0
        update_mode(ctx)
        self.assertEqual(ctx.bad, 0)

        ctx.state["rtt"] = C.HIGH_MS + 50.0
        for _ in range(C.BAD_COUNT):
            update_mode(ctx)
        self.assertEqual(ctx.state["mode"], "Y")
        self.assertTrue(ctx.y_force_key)

        # Interrupted recovery resets good_since; sustained low RTT recovers to X.
        ctx.state["rtt"] = C.LOW_MS - 5.0
        update_mode(ctx)
        self.assertIsNotNone(ctx.good_since)
        ctx.state["rtt"] = C.LOW_MS + 10.0
        update_mode(ctx)
        self.assertIsNone(ctx.good_since)

        ctx.state["rtt"] = C.LOW_MS - 5.0
        update_mode(ctx)
        ctx.good_since = time.monotonic() - (C.RECOVER_S + 0.5)
        update_mode(ctx)
        self.assertEqual(ctx.state["mode"], "X")

    def test_offload_pixels_and_pixels_image(self):
        ctx = GatewayContext()
        fmt, size, data = (None, None, None)
        data, fmt, size = offload_pixels(ctx, {"surface": None})
        self.assertIn("jpeg", fmt)
        self.assertEqual(size, tuple(ctx.y_video["size"]))
        self.assertGreater(len(data), 10)

        # Decode JPEG payload via pixels_image
        img = pixels_image(("jpeg", (4, 4), _tiny_jpeg()))
        self.assertEqual(img.mode, "RGB")
        self.assertEqual(img.size, (4, 4))

        # Decode RGBA raw payload via pixels_image
        raw_bytes = bytes([255, 0, 0, 255] * 4)
        img_raw = pixels_image(("raw", (2, 2), raw_bytes))
        self.assertEqual(img_raw.size, (2, 2))
        self.assertEqual(img_raw.getpixel((0, 0)), (255, 0, 0))

        # Raw pixel offload path with surface
        import pygame

        surf = pygame.Surface((4, 4))
        with mock.patch("Edge_Y.stream.PIXELS_RAW", True):
            raw_out, raw_fmt, raw_size = offload_pixels(ctx, {"surface": surf})
        self.assertEqual(raw_fmt, "raw")
        self.assertEqual(raw_size, (4, 4))
        self.assertEqual(len(raw_out), 4 * 4 * 4)

        with self.assertRaises(Exception):
            pixels_image(("jpeg", (4, 4), b"not-an-image"))

    def test_render_and_stream_fallback_h264_and_jpeg_error_recovery(self):
        ctx = GatewayContext()
        slot = _slot(h264=True)
        ctx.zs["z1"] = slot
        ctx.game.tick = 4
        ctx.state["mode"] = "X"
        render_and_stream_fallback(ctx, seq=7)
        self.assertEqual(len(slot["queue"]), 0)  # not in Y mode

        ctx.state["mode"] = "Y"
        enc = _FakeEncoder()
        ctx.y_encoder = enc
        ctx.y_force_key = True
        render_and_stream_fallback(ctx, seq=7)
        self.assertEqual(enc.keyframes_forced, 1)
        self.assertEqual(enc.surface_calls, 1)
        self.assertFalse(ctx.y_force_key)
        pkt = slot["queue"].popleft()
        self.assertTrue(pkt.startswith(b"y\x01"))
        tick, seq = struct.unpack("!II", pkt[2:10])
        self.assertEqual((tick, seq), (4, 7))

        # Failing H.264 encode falls back cleanly to JPEG and clears encoder.
        ctx.y_encoder = _FakeEncoder(fail_encode=True)
        render_and_stream_fallback(ctx, seq=8)
        self.assertIsNone(ctx.y_encoder)
        pkt_jpg = slot["queue"].popleft()
        self.assertTrue(pkt_jpg.startswith(b"Y"))

    def test_stream_frame_stride_h264_pixels_and_jpeg_passthrough(self):
        ctx = GatewayContext()
        slot = _slot(h264=True)
        ctx.zs["z1"] = slot
        ctx.y_video["stream_every"] = 2
        ctx.game.tick = 3  # skipped due to stride
        stream_frame(ctx, seq=1, frame={"surface": None}, pixels=("jpeg", (4, 4), b"JPG"))
        self.assertEqual(len(slot["queue"]), 0)

        # H.264 encode from pixels tuple
        ctx.game.tick = 4
        ctx.y_encoder = _FakeEncoder()
        ctx.y_force_key = True
        stream_frame(
            ctx,
            seq=2,
            frame={"surface": None},
            pixels=("jpeg", (4, 4), _tiny_jpeg()),
        )
        self.assertEqual(ctx.y_encoder.image_calls, 1)
        self.assertEqual(len(slot["queue"]), 2)  # IDR clears queue, P-frame appends

        # Pre-encoded JPEG passthrough when Z cannot decode H.264
        slot["h264"] = False
        slot["queue"].clear()
        stream_frame(
            ctx,
            seq=3,
            frame={"surface": None},
            pixels=("jpeg", (4, 4), b"RAWJPEGDATA"),
        )
        out = slot["queue"].popleft()
        self.assertTrue(out.startswith(b"Y"))
        self.assertTrue(out.endswith(b"RAWJPEGDATA"))

        # Explicit JPEG helper works standalone too
        broadcast_y_jpeg(ctx, 5, 9, jpeg=b"ABC")
        self.assertTrue(slot["queue"].popleft().endswith(b"ABC"))


class EdgeYAsyncVideoAndChainTests(unittest.IsolatedAsyncioTestCase):
    async def test_apply_y_video_validation_missing_pyav_error_and_rebuild(self):
        ctx = GatewayContext()
        slot = _slot(h264=True)
        slot["queue"].append(b"old-frame")
        ctx.zs["z1"] = slot
        old_enc = _FakeEncoder()
        ctx.y_encoder = old_enc

        # Bad FPS leaves existing encoder untouched.
        bad = await apply_y_video(ctx, {"fps": 25})
        self.assertIn("error", bad)
        self.assertIs(ctx.y_encoder, old_enc)
        self.assertFalse(old_enc.closed)

        # Missing PyAV returns error cleanly.
        with mock.patch("Edge_Y.stream.H264Encoder", None):
            no_av = await apply_y_video(ctx, {"fps": 30})
        self.assertIn("PyAV is unavailable", no_av["error"])

        # Constructor exception keeps existing encoder alive.
        def _boom(*_a, **_kw):
            raise RuntimeError("nvenc missing")

        failed = await apply_y_video(ctx, {"fps": 30}, encoder_cls=_boom)
        self.assertIn("rebuild failed", failed["error"])
        self.assertIs(ctx.y_encoder, old_enc)
        self.assertFalse(old_enc.closed)

        # Valid rebuild closes old encoder, updates video state, clears queue, notifies Z.
        created = []

        class _OkEnc(_FakeEncoder):
            def __init__(self, size, fps, bitrate, gop, encoder=None):
                super().__init__()
                self.args = (size, fps, bitrate, gop, encoder)
                created.append(self)

        applied = await apply_y_video(
            ctx, {"size": [640, 360], "fps": 30, "bitrate": 1_500_000, "gop": 60}, encoder_cls=_OkEnc
        )
        self.assertNotIn("error", applied)
        self.assertEqual(applied["size"], (640, 360))
        self.assertEqual(applied["stream_every"], 2)
        self.assertTrue(old_enc.closed)
        self.assertIs(ctx.y_encoder, created[0])
        self.assertEqual(ctx.state["y_video"]["fps"], 30)
        self.assertTrue(ctx.y_force_key)
        self.assertEqual(len(slot["queue"]), 0)
        stride_msg = json.loads(slot["ctl"].popleft())
        self.assertEqual(stride_msg["t"], "stride")
        self.assertEqual(stride_msg["src"], "y")
        self.assertEqual(stride_msg["n"], 2)

    def test_chain_tick_run_forward_and_game_over(self):
        ctx = GatewayContext()
        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up
        slot = _slot(h264=False)
        ctx.zs["z1"] = slot

        # Split chain: A->B on Y, C->D->E on X
        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "X", "D": "X", "E": "X", "L": "X"})
        self.assertTrue(chain_tick(ctx, "w", 1))
        self.assertTrue(ctx.chain_gate.busy)
        self.assertFalse(chain_tick(ctx, "w", 2))  # SKIP while busy
        self.assertEqual(ctx.up.q.qsize(), 1)
        forwarded = json.loads(ctx.up.q.get_nowait()[1])
        self.assertEqual(forwarded["t"], "stage")
        self.assertEqual(forwarded["stage"], "C")

        # Returning False when stage does not belong to Y
        ctx.chain_gate.done()
        self.assertFalse(run_chain(ctx, "C"))

        # Chain starting on X ships stage A upstream; stall when link is down
        ctx.chain = Chain({"A": "X", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"})
        self.assertTrue(chain_tick(ctx, "a", 3))
        self.assertEqual(json.loads(ctx.up.q.get_nowait()[1])["stage"], "A")
        ctx.chain_gate.done()
        ctx.up.fn = None
        stalls_before = ctx.chain_stats.snapshot()["stalls"]
        chain_tick(ctx, "a", 4)
        self.assertEqual(ctx.chain_stats.snapshot()["stalls"], stalls_before + 1)
        self.assertFalse(ctx.chain_gate.busy)

        # TIMEOUT branch prints & resumes cleanly
        with mock.patch("Edge_Y.chain.CHAIN_TIMEOUT", "0.001"):
            ctx.chain_gate.begin(99, time.monotonic() - 1.0)
            resumed = chain_tick(ctx, "", 5)
            self.assertTrue(resumed)
            self.assertEqual(ctx.chain_gate.timeouts, 1)

        # D->E pixel crossing when Y owns D and X owns E
        ctx.chain_gate.done()
        ctx.up.fn = lambda _d: None
        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "Y", "D": "Y", "E": "X", "L": "X"})
        frame = {}
        apply_stage(ctx, "D", "", 6, frame)
        self.assertIsNotNone(frame["surface"])
        forward_chain(ctx, "E", "", 6, frame)
        raw_msg = ctx.up.q.get_nowait()[1]
        self.assertIsInstance(raw_msg, (bytes, bytearray))

        # client_render crossing ships state to Z via latest-wins queue and releases FlowGate
        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "Y", "D": "Z", "E": "Z", "L": "X"})
        ctx.chain_gate.begin(100, time.monotonic())
        forward_chain(ctx, "D", "", 7, {"surface": None})
        self.assertFalse(ctx.chain_gate.busy)
        z_msg = json.loads(slot["queue"].popleft())
        self.assertEqual(z_msg["t"], "state")
        self.assertEqual(len(slot["ctl"]), 0)

        # Repeated client_render crossings while Z is busy overwrite stale snapshots
        # and leave slot["ctl"] clear for priority control commands (e.g. stop).
        ctx.stream_stats["drops"] = 0
        ctx.game.tick = 101
        forward_chain(ctx, "D", "", 8, {"surface": None})
        ctx.game.tick = 102
        forward_chain(ctx, "D", "", 9, {"surface": None})
        send_to_z(ctx, json.dumps({"t": "test", "cmd": "stop"}))
        self.assertEqual(ctx.stream_stats["drops"], 1)
        self.assertEqual(len(slot["queue"]), 1)
        self.assertEqual(json.loads(slot["queue"].popleft())["tick"], 102)
        self.assertEqual(len(slot["ctl"]), 1)
        self.assertEqual(json.loads(slot["ctl"].popleft())["cmd"], "stop")

        # Chain game over broadcasts once & notifies test runner
        seen = []
        ctx.test_runner = type(
            "R", (), {"plan": None, "on_game_over": lambda self: seen.append(True)}
        )()
        ctx.game.score = 77
        on_chain_game_over(ctx)
        self.assertTrue(ctx.edge_over_sent)
        self.assertFalse(ctx.state["playing"])
        self.assertEqual(seen, [True])
        self.assertEqual(json.loads(slot["queue"].popleft())["t"], "game_over")


if __name__ == "__main__":
    unittest.main()
