"""Unit tests for Cloud_X.state and Cloud_X.video."""
from __future__ import annotations

import asyncio
import csv
import io
import struct
import unittest
from types import SimpleNamespace
from unittest import mock

from PIL import Image

import Cloud_X
from Cloud_X import state as cx_state
from Cloud_X import video as cx_video
from common import config as C
from common import pipeline as P


class _FakeSampler:
    def __init__(self) -> None:
        self.reset_calls = 0

    def reset(self) -> None:
        self.reset_calls += 1


class _FakeEncoder:
    def __init__(self, name: str = "libx264", packets=None, fail_on_close: bool = False) -> None:
        self.name = name
        self.packets = packets if packets is not None else [(b"nal-1", True)]
        self.fail_on_close = fail_on_close
        self.closed = False
        self.force_calls = 0
        self.surface_calls = []
        self.image_calls = []

    def force_keyframe(self) -> None:
        self.force_calls += 1

    def encode_surface(self, surface):
        self.surface_calls.append(surface)
        if callable(self.packets):
            return self.packets(surface)
        return list(self.packets)

    def encode(self, img):
        self.image_calls.append(img.size)
        if callable(self.packets):
            return self.packets(img)
        return list(self.packets)

    def close(self) -> None:
        self.closed = True
        if self.fail_on_close:
            raise RuntimeError("close error")


class _FakeGame:
    def __init__(self, tick: int = 4) -> None:
        self.tick = tick
        self.restored = []
        self.render_surface_calls = []
        self.render_calls = []
        self.snap_payload = {"tick": tick, "player": {"x": 10}}

    def restore(self, snap, effects: bool = True) -> None:
        self.restored.append((snap, effects))

    def render_surface(self, size, fast: bool = True):
        self.render_surface_calls.append((size, fast))
        return f"surface-{size}"

    def render(self, size, quality: int) -> bytes:
        self.render_calls.append((size, quality))
        return b"\xff\xd8FAKEJPEG\xff\xd9"

    def snapshot(self) -> dict:
        return dict(self.snap_payload)


def _make_jpeg_bytes(size=(8, 8)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(120, 40, 200)).save(buf, format="JPEG")
    return buf.getvalue()


class CloudXStateTests(unittest.TestCase):
    def test_public_exports_and_defaults(self) -> None:
        self.assertEqual(Cloud_X.X_BUILD, "ws3.5")
        v1 = cx_state.default_x_video()
        v2 = cx_state.default_x_video()
        v1["fps"] = 123
        self.assertNotEqual(v2["fps"], 123)
        self.assertEqual(v2["size"], tuple(C.X_SIZE))

        ctx = cx_state.ServerContext()
        self.assertEqual(cx_state.x_size(ctx), tuple(C.X_SIZE))
        s1 = cx_state.SessionState()
        s2 = cx_state.SessionState()
        s1.out["queue"].append(b"abc")
        self.assertEqual(len(s2.out["queue"]), 0)

    def test_send_summary_empty_and_populated(self) -> None:
        ctx = cx_state.ServerContext()
        self.assertEqual(cx_state.send_summary(ctx), {})
        ctx.send_wait.extend(
            [
                ("frame", 1.0, 2.0),
                ("frame", 3.0, 6.0),
                ("frame", 2.0, 4.0),
                ("json", 0.5, 1.5),
            ]
        )
        summary = cx_state.send_summary(ctx)
        self.assertEqual(
            summary["frame"],
            {"n": 3, "lock_p50": 2.0, "write_p50": 4.0, "write_max": 6.0},
        )
        self.assertEqual(
            summary["json"],
            {"n": 1, "lock_p50": 0.5, "write_p50": 1.5, "write_max": 1.5},
        )

    def test_encoder_name_branches(self) -> None:
        ctx = cx_state.ServerContext()
        ctx.x_encoder = _FakeEncoder(name="h264_nvenc")
        self.assertEqual(cx_state.encoder_name(ctx), "h264_nvenc")
        ctx.x_encoder = None
        with mock.patch.object(C, "X_CODEC", "jpeg"):
            self.assertEqual(cx_state.encoder_name(ctx), "jpeg")
        with mock.patch.object(C, "X_CODEC", "h264"):
            self.assertIsNone(cx_state.encoder_name(ctx))

    def test_log_frame_noop_and_periodic_flush(self) -> None:
        ctx = cx_state.ServerContext()
        cx_state.log_frame(ctx, 1, 2, "h264", True, 1.23, 500)
        self.assertEqual(ctx.n_logged, 0)

        buf = io.StringIO()
        flush_calls = 0

        class _CountingIO(io.StringIO):
            def flush(self) -> None:
                nonlocal flush_calls
                flush_calls += 1
                super().flush()

        log_f = _CountingIO()
        ctx.log_f = log_f
        ctx.log_w = csv.writer(log_f)
        for i in range(30):
            cx_state.log_frame(ctx, i + 1, i + 10, "h264", i == 0, 2.34, 100 + i)
        self.assertEqual(ctx.n_logged, 30)
        self.assertEqual(flush_calls, 1)
        rows = list(csv.reader(io.StringIO(log_f.getvalue())))
        self.assertEqual(len(rows), 30)
        self.assertEqual(rows[0][1:], ["1", "10", "h264", "1", "2.3", "100"])

    def test_reset_run_resources(self) -> None:
        ctx = cx_state.ServerContext(
            resources=_FakeSampler(),
            machine=_FakeSampler(),
        )
        ctx.send_wait.append(("json", 1.0, 2.0))
        ctx.out_q_max = 12
        cx_state.reset_run_resources(ctx)
        self.assertEqual(ctx.resources.reset_calls, 1)
        self.assertEqual(ctx.machine.reset_calls, 1)
        self.assertEqual(len(ctx.send_wait), 0)
        self.assertEqual(ctx.out_q_max, 0)


class CloudXVideoTests(unittest.IsolatedAsyncioTestCase):
    async def test_apply_video_missing_pyav_and_bad_settings(self) -> None:
        ctx = cx_state.ServerContext()
        with mock.patch.object(cx_video, "H264Encoder", None):
            res = await cx_video.apply_video(ctx, {"fps": 60})
        self.assertEqual(res["t"], "error")
        self.assertIn("unavailable", res["message"])

        res_bad_fps = await cx_video.apply_video(
            ctx, {"fps": 25}, encoder_cls=_FakeEncoder
        )
        self.assertEqual(res_bad_fps["t"], "error")
        self.assertIn("bad settings", res_bad_fps["message"])

        res_bad_type = await cx_video.apply_video(
            ctx, {"fps": "not-an-int"}, encoder_cls=_FakeEncoder
        )
        self.assertEqual(res_bad_type["t"], "error")
        self.assertIn("bad settings", res_bad_type["message"])

    async def test_apply_video_rebuild_failure_keeps_old_encoder(self) -> None:
        old = _FakeEncoder(name="old-x264")
        ctx = cx_state.ServerContext(x_encoder=old)
        old_video = dict(ctx.x_video)

        def boom(*args, **kwargs):
            raise RuntimeError("nvenc missing")

        res = await cx_video.apply_video(ctx, {"fps": 30}, encoder_cls=boom)
        self.assertEqual(res["t"], "error")
        self.assertIn("rebuild failed", res["message"])
        self.assertIs(ctx.x_encoder, old)
        self.assertFalse(old.closed)
        self.assertEqual(ctx.x_video, old_video)

    async def test_apply_video_success_swaps_and_closes_old(self) -> None:
        old = _FakeEncoder(name="old-x264", fail_on_close=True)
        ctx = cx_state.ServerContext(x_encoder=old)

        def build(size, fps, bitrate, gop, encoder="libx264", intra_refresh=False):
            return _FakeEncoder(name=f"{encoder}:{size[0]}x{size[1]}@{fps}")

        res = await cx_video.apply_video(
            ctx,
            {
                "size": [1280, 720],
                "fps": 30,
                "gop": 60,
                "bitrate": 2_000_000,
                "intra_refresh": True,
                "encoder": "h264_nvenc",
            },
            encoder_cls=build,
        )
        self.assertTrue(old.closed)
        self.assertEqual(res["t"], "video_ok")
        self.assertEqual(res["size"], [1280, 720])
        self.assertEqual(res["fps"], 30)
        self.assertEqual(res["stream_every"], 2)
        self.assertTrue(res["intra_refresh"])
        self.assertEqual(ctx.x_video["size"], (1280, 720))
        self.assertEqual(ctx.x_video["stream_every"], 2)

    async def test_emit_frame_stride_skip(self) -> None:
        ctx = cx_state.ServerContext(game=_FakeGame(tick=3))
        ctx.x_video["stream_every"] = 2
        session = cx_state.SessionState(z_h264=False)
        res = await cx_video.emit_frame(ctx, session, seq=10)
        self.assertIsNone(res)
        self.assertIsNone(session.out["jpeg"])
        self.assertFalse(session.out["ev"].is_set())

    async def test_emit_frame_h264_reuse_surface_and_backlog_resync(self) -> None:
        enc = _FakeEncoder(packets=[(b"pktA", True), (b"pktB", False)])
        ctx = cx_state.ServerContext(
            game=_FakeGame(tick=4),
            x_encoder=enc,
            chain=object(),
        )
        session = cx_state.SessionState(z_h264=True, force_key=True)
        # Pre-fill queue with 89 items so appending 2 triggers len > 90 resync.
        session.out["queue"].extend([b"old"] * 89)
        nbytes = await cx_video.emit_frame(
            ctx,
            session,
            seq=77,
            stage_ctx={"surface": "pre-surf", "render_ms": 1.5, "sim_ms": 0.4},
        )
        self.assertEqual(nbytes, 8)
        self.assertEqual(enc.force_calls, 1)
        self.assertFalse(session.force_key)
        self.assertEqual(enc.surface_calls, ["pre-surf"])
        self.assertEqual(ctx.game.render_surface_calls, [])
        self.assertEqual(len(session.out["queue"]), 0)
        self.assertTrue(session.out["need_key"])
        self.assertTrue(session.out["ev"].is_set())

        # Normal queue without overflow preserves packets & renders surface when omitted
        session2 = cx_state.SessionState(z_h264=True, force_key=False)
        nbytes2 = await cx_video.emit_frame(ctx, session2, seq=78)
        self.assertEqual(nbytes2, 8)
        self.assertEqual(len(ctx.game.render_surface_calls), 1)
        self.assertEqual(len(session2.out["queue"]), 2)
        first = session2.out["queue"][0]
        self.assertEqual(first[:2], b"x\x01")
        self.assertEqual(struct.unpack("!II", first[2:10]), (4, 78))
        self.assertEqual(first[10:], b"pktA")

    async def test_emit_frame_h264_error_falls_back_to_jpeg(self) -> None:
        def fail_encode(surface):
            raise ValueError("encoder died")

        enc = _FakeEncoder(packets=fail_encode)
        ctx = cx_state.ServerContext(game=_FakeGame(tick=9), x_encoder=enc)
        session = cx_state.SessionState(z_h264=True)
        nbytes = await cx_video.emit_frame(ctx, session, seq=3)
        self.assertIsNone(ctx.x_encoder)
        self.assertGreater(nbytes, 0)
        self.assertTrue(session.out["jpeg"].startswith(b"X"))
        self.assertEqual(struct.unpack("!II", session.out["jpeg"][1:9]), (9, 3))
        self.assertTrue(session.out["ev"].is_set())

    async def test_emit_frame_jpeg_mode(self) -> None:
        ctx = cx_state.ServerContext(game=_FakeGame(tick=5), x_encoder=None)
        session = cx_state.SessionState(z_h264=False)
        nbytes = await cx_video.emit_frame(ctx, session, seq=11)
        self.assertEqual(nbytes, len(b"\xff\xd8FAKEJPEG\xff\xd9"))
        self.assertEqual(
            session.out["jpeg"],
            b"X" + struct.pack("!II", 5, 11) + b"\xff\xd8FAKEJPEG\xff\xd9",
        )
        self.assertTrue(session.out["ev"].is_set())

    async def test_emit_pixels_paths(self) -> None:
        sent = []

        async def send_fn(msg):
            sent.append(msg)

        # 1. JPEG -> H.264 encode + final_message when chain.stream_tier == "X"
        enc = _FakeEncoder(packets=[(b"h264-chunk", True)])
        ctx = cx_state.ServerContext(
            game=_FakeGame(tick=12),
            x_encoder=enc,
            chain=SimpleNamespace(stream_tier="X"),
        )
        session = cx_state.SessionState(z_h264=True, force_key=True)
        jpg = _make_jpeg_bytes((8, 6))
        await cx_video.emit_pixels(
            ctx, session, send_fn, seq=50, fmt="jpeg", size=(8, 6), data=jpg, snapshot={"tick": 12}
        )
        self.assertEqual(ctx.game.restored, [({"tick": 12}, False)])
        self.assertEqual(enc.force_calls, 1)
        self.assertEqual(enc.image_calls, [(8, 6)])
        self.assertEqual(len(session.out["queue"]), 1)
        self.assertEqual(len(sent), 1)
        self.assertIn('"t": "final"', sent[0])

        # 2. RAW RGBA -> H.264 encode
        raw = bytes([255, 0, 0, 255] * 4)
        session_raw = cx_state.SessionState(z_h264=True, force_key=False)
        await cx_video.emit_pixels(
            ctx, session_raw, send_fn, seq=51, fmt="raw", size=(2, 2), data=raw
        )
        self.assertEqual(enc.image_calls[-1], (2, 2))
        self.assertEqual(len(session_raw.out["queue"]), 1)

        # 3. H.264 failure nulls encoder and records stall
        bad_enc = _FakeEncoder(packets=lambda img: (_ for _ in ()).throw(RuntimeError("bad")))
        ctx.x_encoder = bad_enc
        before_stalls = ctx.chain_stats.snapshot()["stalls"]
        await cx_video.emit_pixels(
            ctx,
            cx_state.SessionState(z_h264=True),
            send_fn,
            seq=52,
            fmt="jpeg",
            size=(8, 6),
            data=jpg,
        )
        self.assertIsNone(ctx.x_encoder)
        self.assertEqual(ctx.chain_stats.snapshot()["stalls"], before_stalls + 1)

        # 4. JPEG passthrough when no H.264 encoder
        s_jpg = cx_state.SessionState(z_h264=False)
        await cx_video.emit_pixels(
            ctx, s_jpg, send_fn, seq=53, fmt="jpeg", size=(8, 6), data=jpg
        )
        self.assertEqual(s_jpg.out["jpeg"], b"X" + struct.pack("!II", 12, 53) + jpg)
        self.assertTrue(s_jpg.out["ev"].is_set())

        # 5. RAW without H.264 stalls
        stalls_before_raw = ctx.chain_stats.snapshot()["stalls"]
        await cx_video.emit_pixels(
            ctx, s_jpg, send_fn, seq=54, fmt="raw", size=(2, 2), data=raw
        )
        self.assertEqual(ctx.chain_stats.snapshot()["stalls"], stalls_before_raw + 1)


if __name__ == "__main__":
    unittest.main()
