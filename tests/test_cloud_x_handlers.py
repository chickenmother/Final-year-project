"""Unit tests for Cloud_X.handlers and x_server facade parity."""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import Cloud_X
import x_server
from Cloud_X import handlers as cx_handlers
from Cloud_X import state as cx_state
from common import pipeline as P
from common.leaderboard import Leaderboard


class _FakeWebSocket:
    def __init__(self, messages) -> None:
        self.remote_address = ("127.0.0.1", 54321)
        self._messages = list(messages)
        self.sent = []

    async def send(self, data) -> None:
        self.sent.append(data)

    def __aiter__(self):
        self._idx = 0
        return self

    async def __anext__(self):
        if self._idx >= len(self._messages):
            raise StopAsyncIteration
        item = self._messages[self._idx]
        self._idx += 1
        await asyncio.sleep(0)
        return item


class CloudXHandlerPayloadTests(unittest.TestCase):
    def test_build_stats_payload_branches(self) -> None:
        ctx = cx_state.ServerContext()
        session = cx_state.SessionState(stats_on=False)
        self.assertIsNone(cx_handlers.build_stats_payload(ctx, session))

        # stats_on=False with active chain emits chain-only x_stats
        ctx.chain = object()
        payload_chain = cx_handlers.build_stats_payload(ctx, session)
        self.assertEqual(payload_chain["t"], "x_stats")
        self.assertIn("chain", payload_chain)
        self.assertNotIn("build", payload_chain)

        # stats_on=True with immature stats -> fps=0.0, send_wait & out_queue tracked
        session.stats_on = True
        session.out["queue"].extend([b"1", b"2", b"3"])
        ctx.send_wait.append(("json", 0.5, 1.0))
        payload_on = cx_handlers.build_stats_payload(ctx, session)
        self.assertEqual(payload_on["t"], "x_stats")
        self.assertEqual(payload_on["fps"], 0.0)
        self.assertEqual(payload_on["build"], cx_state.X_BUILD)
        self.assertEqual(payload_on["out_queue"], {"now": 3, "max": 3})
        self.assertIn("send_wait_ms", payload_on)

        # mature stats snapshot merges encode telemetry
        now = 10.0
        ctx.stats = Cloud_X.ServerContext().stats
        ctx.stats._clock = lambda: now
        ctx.stats.add(2.0, 400, True, when=9.0)
        ctx.stats.add(4.0, 600, False, when=9.9)
        payload_mature = cx_handlers.build_stats_payload(ctx, session)
        self.assertIn("encode_p50", payload_mature)
        self.assertEqual(payload_mature["encode_p50"], 3.0)

    def test_handle_placement_variants_and_errors(self) -> None:
        ctx = cx_state.ServerContext()
        session = cx_state.SessionState(playing=True, paused=True, streaming=True)
        session.out["queue"].append(b"stale")
        session.out["jpeg"] = b"jpeg"

        # Invalid tasks table rejected
        bad = cx_handlers.handle_placement(ctx, session, {"tasks": {"A": "INVALID"}})
        self.assertEqual(bad["t"], "error")
        self.assertEqual(bad["command"], "placement")

        # Invalid non-custom split (missing D/E or A/B split) rejected
        split_ab = cx_handlers.handle_placement(
            ctx,
            session,
            {"tasks": {"A": "Y", "B": "X", "C": "X", "D": "X", "E": "X", "L": "X"}},
        )
        self.assertEqual(split_ab["t"], "error")
        self.assertIn("A/B split", split_ab["message"])

        # Custom placement enables Chain & playing
        custom_tasks = {"A": "Y", "B": "X", "C": "X", "D": "Y", "E": "Y", "L": "X"}
        ok_custom = cx_handlers.handle_placement(
            ctx, session, {"custom": True, "tasks": custom_tasks}
        )
        self.assertEqual(ok_custom["t"], "placement_ok")
        self.assertTrue(ok_custom["custom"])
        self.assertIsNotNone(ctx.chain)
        self.assertEqual(ctx.placement_owner, ["B", "C", "L"])
        self.assertFalse(session.remote_ab)
        self.assertFalse(session.edge_mode)
        self.assertTrue(session.playing)

        # Offload A/B
        offload_ab = cx_handlers.handle_placement(
            ctx,
            session,
            {"tasks": {"A": "Y", "B": "Y", "C": "X", "D": "X", "E": "X", "L": "X"}},
        )
        self.assertEqual(offload_ab["t"], "placement_ok")
        self.assertIsNone(ctx.chain)
        self.assertTrue(session.remote_ab)
        self.assertFalse(session.edge_mode)

        # All Edge stops stepping/streaming and clears queues
        all_edge = cx_handlers.handle_placement(
            ctx,
            session,
            {"tasks": {"A": "Y", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"}},
        )
        self.assertEqual(all_edge["t"], "placement_ok")
        self.assertTrue(session.edge_mode)
        self.assertFalse(session.playing)
        self.assertFalse(session.paused)
        self.assertFalse(session.streaming)
        self.assertEqual(len(session.out["queue"]), 0)
        self.assertIsNone(session.out["jpeg"])

    def test_handle_task_leaderboard_submit_top_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctx = cx_state.ServerContext(
                leaderboard=Leaderboard(os.path.join(tmp, "lb.db"))
            )
            wrong_id = cx_handlers.handle_task_leaderboard(ctx, {"id": "A", "op": "top"})
            self.assertFalse(wrong_id["ok"])
            self.assertIn("not on X", wrong_id["error"])

            bad_op = cx_handlers.handle_task_leaderboard(ctx, {"id": "L", "op": "bogus"})
            self.assertFalse(bad_op["ok"])
            self.assertIn("unknown L op", bad_op["error"])

            sub = cx_handlers.handle_task_leaderboard(
                ctx,
                {"id": "L", "op": "submit", "entry": {"name": "alice", "score": 88}},
            )
            self.assertTrue(sub["ok"])

            top = cx_handlers.handle_task_leaderboard(ctx, {"id": "L", "op": "top", "top": 5})
            self.assertTrue(top["ok"])
            self.assertEqual(top["count"], 1)
            self.assertEqual(top["rows"][0]["score"], 88)
            ctx.leaderboard.close()


class CloudXAsyncHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_handle_x_message_control_flow(self) -> None:
        ctx = cx_state.ServerContext()
        session = cx_state.SessionState(playing=False)
        sent = []

        async def send_fn(data):
            sent.append(data)

        # Ping echoes pong
        await cx_handlers.handle_x_message(
            ctx, session, send_fn, {"t": "ping", "ts": 1234.5}
        )
        self.assertEqual(json.loads(sent[-1])["t"], "pong")

        # Start with bad config falls back to defaults safely
        await cx_handlers.handle_x_message(
            ctx,
            session,
            send_fn,
            {"t": "start", "workload": "light", "seed": 99, "config": {"bad": 1}},
        )
        self.assertTrue(session.playing)
        self.assertEqual(ctx.game.seed, 99)

        # Pause / resume / caps / need_idr / stream / stats / video
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "pause"})
        self.assertTrue(session.paused)
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "resume"})
        self.assertFalse(session.paused)

        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "caps", "h264": True})
        self.assertTrue(session.z_h264)
        self.assertTrue(session.force_key)

        session.force_key = False
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "need_idr"})
        self.assertTrue(session.force_key)

        session.out["queue"].append(b"q")
        session.out["jpeg"] = b"j"
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "stream", "on": False})
        self.assertFalse(session.streaming)
        self.assertEqual(len(session.out["queue"]), 0)
        self.assertIsNone(session.out["jpeg"])
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "stream", "on": True})
        self.assertTrue(session.streaming)
        self.assertTrue(session.force_key)

        with mock.patch.object(
            cx_handlers, "apply_video", new=mock.AsyncMock(return_value={"t": "video_ok"})
        ):
            session.force_key = False
            session.out["queue"].append(b"old")
            await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "video"})
        self.assertTrue(session.force_key)
        self.assertEqual(len(session.out["queue"]), 0)
        self.assertEqual(json.loads(sent[-1])["t"], "video_ok")

        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "stats", "on": True})
        self.assertTrue(session.stats_on)

        # snap restores & clears resync
        ctx.resync = True
        snap = ctx.game.snapshot()
        snap["tick"] = 5
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "snap", "s": snap})
        self.assertFalse(ctx.resync)
        self.assertEqual(ctx.game.tick, 5)

        # render overdraw and reset_resources
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "render", "overdraw": 1})
        ctx.out_q_max = 7
        ctx.send_wait.append(("json", 1.0, 1.0))
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "reset_resources"})
        self.assertEqual(ctx.out_q_max, 0)
        self.assertEqual(len(ctx.send_wait), 0)

        # stop clears playing & emits stopped
        await cx_handlers.handle_x_message(ctx, session, send_fn, {"t": "stop"})
        self.assertFalse(session.playing)
        self.assertEqual(json.loads(sent[-1])["t"], "stopped")

    async def test_handle_x_message_in_state_and_resync_and_gameover(self) -> None:
        ctx = cx_state.ServerContext()
        session = cx_state.SessionState(playing=True, streaming=True)
        sent = []

        async def send_fn(data):
            sent.append(data)

        await cx_handlers.handle_x_message(
            ctx, session, send_fn, {"t": "start", "workload": "light", "seed": 7}
        )
        with mock.patch.object(cx_handlers, "emit_frame", new=mock.AsyncMock()) as emit_mock:
            # Valid tick 1
            await cx_handlers.handle_x_message(
                ctx, session, send_fn, {"t": "in", "tick": 1, "seq": 10, "keys": {}}
            )
            emit_mock.assert_awaited_once()
            self.assertEqual(ctx.game.tick, 1)

            # Out-of-order tick (10 != 2) is ignored without stepping
            await cx_handlers.handle_x_message(
                ctx, session, send_fn, {"t": "in", "tick": 10, "seq": 11, "keys": {}}
            )
            self.assertEqual(ctx.game.tick, 1)

            # Remote A/B ("state") restores and steps C, triggering need_snap fallback not on "state"
            snap = ctx.game.snapshot()
            await cx_handlers.handle_x_message(
                ctx, session, send_fn, {"t": "state", "seq": 12, "s": snap}
            )
            self.assertEqual(ctx.game.tick, 1)
            self.assertEqual(emit_mock.await_count, 2)

        # Force game_over on next state tick -> emits game_over once
        ctx.game.player.hp = 0
        ctx.game.game_over = True
        with mock.patch.object(cx_handlers, "emit_frame", new=mock.AsyncMock()) as emit_mock:
            await cx_handlers.handle_x_message(
                ctx, session, send_fn, {"t": "state", "seq": 13, "s": ctx.game.snapshot()}
            )
        emit_mock.assert_not_awaited()
        self.assertTrue(ctx.game_over_sent)
        self.assertFalse(session.playing)
        self.assertEqual(json.loads(sent[-1])["t"], "game_over")

    async def test_handler_session_lifecycle_text_and_binary(self) -> None:
        ctx = cx_state.ServerContext()
        pixels_msg = P.pixels_message(
            1, 9, "jpeg", (8, 8), ctx.game.snapshot(), b"\xff\xd8JPEG\xff\xd9"
        )
        ws = _FakeWebSocket(
            [
                json.dumps({"t": "placement", "custom": True, "tasks": {"A": "Y", "B": "Y", "C": "Y", "D": "Y", "E": "X", "L": "X"}}),
                pixels_msg,
                json.dumps({"t": "stop"}),
            ]
        )
        with mock.patch.object(cx_handlers, "emit_pixels", new=mock.AsyncMock()) as px_mock:
            await cx_handlers.handler(ws, ctx)
        px_mock.assert_awaited_once()
        decoded = [json.loads(s) for s in ws.sent]
        self.assertEqual([d["t"] for d in decoded], ["need_snap", "placement_ok", "stopped"])


class CloudXFacadeParityTests(unittest.TestCase):
    def test_x_server_reexports_match_cloud_x_package(self) -> None:
        self.assertIsInstance(x_server.CTX, Cloud_X.ServerContext)
        for name in (
            "X_BUILD",
            "ServerContext",
            "SessionState",
            "apply_video",
            "build_stats_payload",
            "default_x_video",
            "emit_frame",
            "emit_pixels",
            "encoder_name",
            "handle_placement",
            "handle_stage_message",
            "handle_task_leaderboard",
            "handle_x_message",
            "log_frame",
            "reset_run_resources",
            "run_chain",
            "send_summary",
            "x_size",
        ):
            self.assertIs(getattr(x_server, name), getattr(Cloud_X, name), name)


if __name__ == "__main__":
    unittest.main()
