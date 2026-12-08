"""Unit tests for Cloud_X.chain."""
from __future__ import annotations

import json
import unittest
from unittest import mock

from Cloud_X import chain as cx_chain
from Cloud_X import state as cx_state
from common import pipeline as P


class _DummyChain:
    def __init__(self, run, forward) -> None:
        self._run = run
        self._forward = forward
        self.calls = []

    def local_run(self, stage: str, tier: str):
        self.calls.append((stage, tier))
        return list(self._run), self._forward


class _FakeChainGame:
    def __init__(self, tick: int = 7, game_over: bool = False) -> None:
        self.tick = tick
        self.game_over = game_over
        self.score = 120
        self.deaths = 2
        self.ops = []
        self.restored = []

    def restore(self, snap, effects: bool = True) -> None:
        self.restored.append((snap, effects))

    def step_a(self, keys) -> None:
        self.ops.append(("A", keys))

    def step_b(self) -> None:
        self.ops.append(("B",))

    def step_c(self) -> None:
        self.ops.append(("C",))

    def render_surface(self, size, fast: bool = True):
        self.ops.append(("D_surface", size, fast))
        return "fake-surf"

    def render(self, size, quality: int) -> bytes:
        self.ops.append(("D_jpeg", size, quality))
        return b"\xff\xd8JPEG\xff\xd9"

    def snapshot(self) -> dict:
        return {"tick": self.tick, "player": {"x": 1}}


class CloudXChainTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_chain_not_ours_returns_none(self) -> None:
        ctx = cx_state.ServerContext(
            game=_FakeChainGame(),
            chain=_DummyChain([], "B"),
        )
        sent = []

        async def send_fn(data):
            sent.append(data)

        res = await cx_chain.run_chain(ctx, send_fn, "A", {"w": 1}, seq=1, snapshot={"tick": 1})
        self.assertIsNone(res)
        self.assertEqual(sent, [])
        self.assertEqual(ctx.game.restored, [])

    async def test_run_chain_state_crossing_steps_abc_and_forwards(self) -> None:
        ctx = cx_state.ServerContext(
            game=_FakeChainGame(tick=5),
            chain=_DummyChain(["A", "B", "C"], "D"),
        )
        sent = []

        async def send_fn(data):
            sent.append(data)

        res = await cx_chain.run_chain(
            ctx, send_fn, "A", {"up": True}, seq=12, snapshot={"tick": 4}
        )
        self.assertEqual(ctx.game.restored, [({"tick": 4}, False)])
        self.assertEqual(ctx.game.ops, [("A", {"up": True}), ("B",), ("C",)])
        self.assertFalse(res["stream_here"])
        self.assertFalse(res["ended"])
        self.assertIsNotNone(res["sim_ms"])
        self.assertIsNotNone(res["hit_ms"])
        self.assertEqual(len(sent), 1)
        msg = json.loads(sent[0])
        self.assertEqual(msg["t"], "stage")
        self.assertEqual(msg["stage"], "D")
        self.assertEqual(msg["seq"], 12)
        self.assertEqual(ctx.chain_stats.snapshot()["state_msgs"], 1)

    async def test_run_chain_pixels_crossing_to_e_on_y(self) -> None:
        ctx = cx_state.ServerContext(
            game=_FakeChainGame(tick=9),
            chain=_DummyChain(["D"], "E"),
        )
        sent = []

        async def send_fn(data):
            sent.append(data)

        res = await cx_chain.run_chain(ctx, send_fn, "D", {}, seq=20, snapshot=None)
        self.assertIsNotNone(res["surface"])
        self.assertIsNotNone(res["render_ms"])
        self.assertFalse(res["ended"])
        self.assertEqual(len(sent), 1)
        parsed = P.parse_pixels(sent[0])
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[0], 9)
        self.assertEqual(parsed[1], 20)
        self.assertEqual(ctx.chain_stats.snapshot()["pixel_msgs"], 1)

    async def test_run_chain_terminal_d_and_e_on_x(self) -> None:
        ctx = cx_state.ServerContext(
            game=_FakeChainGame(tick=11),
            chain=_DummyChain(["D", "E"], None),
        )
        sent = []

        async def send_fn(data):
            sent.append(data)

        res = await cx_chain.run_chain(ctx, send_fn, "D", {}, seq=30, snapshot=None)
        self.assertTrue(res["stream_here"])
        self.assertTrue(res["ended"])
        self.assertEqual(sent, [])

    async def test_handle_stage_message_guards(self) -> None:
        ctx = cx_state.ServerContext(game=_FakeChainGame(), chain=_DummyChain(["D", "E"], None))
        sent = []

        async def send_fn(data):
            sent.append(data)

        # Not playing -> no-op
        s_idle = cx_state.SessionState(playing=False)
        await cx_chain.handle_stage_message(
            ctx, s_idle, send_fn, {"t": "stage", "stage": "BAD"}
        )
        self.assertEqual(sent, [])

        # Bad stage message -> prints and returns cleanly
        s_bad = cx_state.SessionState(playing=True)
        await cx_chain.handle_stage_message(
            ctx, s_bad, send_fn, {"t": "stage", "stage": "BAD"}
        )
        self.assertEqual(sent, [])

        # Paused -> returns after parsing without running stages
        s_paused = cx_state.SessionState(playing=True, paused=True)
        await cx_chain.handle_stage_message(
            ctx,
            s_paused,
            send_fn,
            {"t": "stage", "stage": "D", "tick": 1, "seq": 2, "keys": {}},
        )
        self.assertEqual(ctx.game.ops, [])

    async def test_handle_stage_message_streams_and_ends_and_handles_game_over(self) -> None:
        ctx = cx_state.ServerContext(
            game=_FakeChainGame(tick=15, game_over=False),
            chain=_DummyChain(["D", "E"], None),
        )
        session = cx_state.SessionState(playing=True)
        sent = []

        async def send_fn(data):
            sent.append(data)

        msg = {"t": "stage", "stage": "D", "tick": 15, "seq": 44, "keys": {}}
        with mock.patch.object(cx_chain, "emit_frame", new=mock.AsyncMock()) as emit_mock:
            await cx_chain.handle_stage_message(ctx, session, send_fn, msg)
        emit_mock.assert_awaited_once()
        self.assertEqual(len(sent), 1)
        self.assertEqual(json.loads(sent[0])["t"], "final")

        # Now trigger game_over: sends game_over + final, does not emit_frame, flips playing=False
        ctx.game.game_over = True
        sent.clear()
        with mock.patch.object(cx_chain, "emit_frame", new=mock.AsyncMock()) as emit_mock:
            await cx_chain.handle_stage_message(ctx, session, send_fn, msg)
        emit_mock.assert_not_awaited()
        self.assertTrue(ctx.game_over_sent)
        self.assertFalse(session.playing)
        types = [json.loads(item)["t"] for item in sent]
        self.assertEqual(types, ["game_over", "final"])


if __name__ == "__main__":
    unittest.main()
