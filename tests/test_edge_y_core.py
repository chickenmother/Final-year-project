"""Unit tests for Edge_Y.state and Edge_Y.transport."""
from __future__ import annotations

import asyncio
import collections
import json
import sys
import unittest
from pathlib import Path
from websockets.exceptions import ConnectionClosed

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.pipeline import Chain
from common.testplan import PlanError
from Edge_Y.state import (
    GatewayContext,
    chain_tick_rate,
    count_offload,
    default_state,
    default_y_video,
    game_summary,
    refresh_task_stats,
    set_delay,
    video_override,
    window_fps,
    window_frame_kb,
    y_size,
)
from Edge_Y.transport import (
    DelayLine,
    _lb_timeout,
    all_h264,
    broadcast,
    send_caps,
    send_stream,
    send_to_z,
    send_x_control,
    set_stream_hold,
    stream_allowed,
    submit_score,
    z_sender,
)


def _slot(h264=False):
    return {
        "queue": collections.deque(),
        "ev": asyncio.Event(),
        "h264": h264,
        "ctl": collections.deque(),
    }


class EdgeYStateTests(unittest.TestCase):
    def test_context_isolation_and_y_size(self):
        c1 = GatewayContext()
        c2 = GatewayContext()
        c1.state["mode"] = "Y"
        c1.y_video["size"] = (1280, 720)
        self.assertEqual(default_state()["mode"], "X")
        self.assertEqual(c2.state["mode"], "X")
        self.assertEqual(y_size(c1), (1280, 720))
        self.assertEqual(y_size(c2), tuple(default_y_video()["size"]))

    def test_count_offload_sliding_window_and_total(self):
        ctx = GatewayContext()
        count_offload(ctx, 1024, now=10.0)
        count_offload(ctx, 2048, now=10.5)
        self.assertEqual(ctx.offload["n"], 2)
        self.assertEqual(ctx.offload["bytes"], 3072)
        self.assertEqual(ctx.offload["total"], 3072)
        self.assertEqual(ctx.offload["kb_s"], 3.0)
        self.assertEqual(ctx.state["offload"], ctx.offload)

        # Samples strictly older than now - 1.0 expire from the sliding window,
        # while total stays cumulative.
        count_offload(ctx, 512, now=11.1)
        self.assertEqual(ctx.offload["n"], 2)
        self.assertEqual(ctx.offload["bytes"], 2560)
        self.assertEqual(ctx.offload["total"], 3584)
        self.assertEqual(ctx.offload["kb_s"], 2.5)

    def test_set_delay_clamps_and_updates_links(self):
        ctx = GatewayContext()
        set_delay(ctx, 150)
        self.assertEqual(ctx.state["delay_ms"], 150.0)

        ctx.up = DelayLine("up")
        ctx.down = DelayLine("down")
        set_delay(ctx, -20)
        self.assertEqual(ctx.state["delay_ms"], 0.0)
        self.assertEqual(ctx.up.delay, 0.0)
        self.assertEqual(ctx.down.delay, 0.0)

        set_delay(ctx, 999)
        self.assertEqual(ctx.state["delay_ms"], 400.0)
        self.assertAlmostEqual(ctx.up.delay, 0.2)
        self.assertAlmostEqual(ctx.down.delay, 0.2)

    def test_window_fps_and_frame_kb(self):
        times = collections.deque([1.0, 1.5, 2.2])
        self.assertEqual(window_fps(times, now=2.3), 2.0)
        self.assertEqual(list(times), [1.5, 2.2])
        self.assertEqual(window_fps(times, now=10.0), 0.0)

        sizes = collections.deque([(1.0, 2048), (1.8, 1024), (2.2, 3072)])
        self.assertEqual(window_frame_kb(sizes, now=2.5), 2.0)
        self.assertEqual(window_frame_kb(sizes, now=10.0), 0.0)

    def test_chain_tick_rate_and_refresh_task_stats(self):
        ctx = GatewayContext()
        self.assertIsNone(chain_tick_rate(ctx, now=10.0))
        ctx.chain_ticks.append((5.0, 10))
        ctx.chain_ticks.append((6.0, 70))
        self.assertIsNone(chain_tick_rate(ctx, now=10.0))  # stale > 2s ago

        ctx.chain_ticks.clear()
        ctx.chain_ticks.append((9.0, 10))
        ctx.chain_ticks.append((9.0, 20))
        self.assertIsNone(chain_tick_rate(ctx, now=9.5))  # zero span

        ctx.chain_ticks.clear()
        ctx.chain_ticks.append((8.5, 10))
        ctx.chain_ticks.append((9.5, 70))
        self.assertEqual(chain_tick_rate(ctx, now=10.0), 60.0)

        ctx.chain = Chain({"A": "Y", "B": "X", "C": "Y", "D": "Y", "E": "Y", "L": "X"})
        ctx.chain_stats.stall(10)
        ctx.chain_gate.begin(1, 10.0)
        ctx.chain_gate.timeouts = 2
        refresh_task_stats(ctx, now=10.0)
        self.assertEqual(ctx.state["stalls"], 1)
        self.assertEqual(ctx.state["chain_ticks_s"], 60.0)
        self.assertEqual(ctx.state["chain_timeouts"], 2)
        self.assertTrue(ctx.state["chain_inflight"])
        self.assertEqual(ctx.state["channels"]["stream_tier"], "Y")

    def test_video_override_validation_and_parsing(self):
        self.assertEqual(video_override({}), {})
        parsed = video_override({"FYP_VIDEO_SIZE": "1280x720", "FYP_VIDEO_FPS": "30"})
        self.assertEqual(parsed, {"size": [1280, 720], "fps": 30, "stream_every": 2})

        with self.assertRaises(PlanError):
            video_override({"FYP_VIDEO_SIZE": "bad"})
        with self.assertRaises(PlanError):
            video_override({"FYP_VIDEO_FPS": "abc"})
        with self.assertRaises(PlanError):
            video_override({"FYP_VIDEO_FPS": "25"})

    def test_game_summary_fields(self):
        ctx = GatewayContext()
        summary = game_summary(ctx)
        self.assertEqual(summary["score"], ctx.game.score)
        self.assertEqual(summary["deaths"], ctx.game.deaths)
        self.assertEqual(summary["tick"], ctx.game.tick)
        self.assertEqual(summary["hp"], ctx.game.player.hp)
        self.assertEqual(summary["workload"], ctx.game.workload.name)


class EdgeYTransportTests(unittest.TestCase):
    def test_broadcast_keyframe_and_queue_overflow_idr_recovery(self):
        ctx = GatewayContext()
        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up
        slot = _slot(h264=True)
        ctx.zs["z1"] = slot

        # Non-pixel JSON message does not add to y_frame_sizes, does wake slot.
        broadcast(ctx, json.dumps({"t": "hello"}), keyframe=True)
        self.assertEqual(len(ctx.y_frame_sizes), 0)
        self.assertEqual(len(slot["queue"]), 1)
        self.assertTrue(slot["ev"].is_set())

        # GOP queue for P-frames clears only on keyframe=True and overflows >30.
        for i in range(31):
            broadcast(ctx, b"x" + bytes([0, 0, 0, 0, i]), keyframe=False)
        self.assertEqual(ctx.stream_stats["drops"], 1)
        self.assertEqual(ctx.stream_stats["idr"], 1)
        self.assertEqual(ctx.stream_stats["queue_max"], 31)
        queued = []
        while not up.q.empty():
            queued.append(json.loads(up.q.get_nowait()[1]))
        self.assertIn({"t": "need_idr"}, queued)

        # Y-sourced overflow sets y_force_key instead of sending need_idr to X.
        ctx.y_force_key = False
        for i in range(32):
            broadcast(ctx, b"y" + bytes([0, 0, 0, 0, i]), keyframe=False)
        self.assertTrue(ctx.y_force_key)

    def test_all_h264_send_caps_stream_and_holds(self):
        ctx = GatewayContext()
        self.assertFalse(all_h264(ctx))
        ctx.zs["z1"] = _slot(h264=True)
        self.assertTrue(all_h264(ctx))
        ctx.zs["z2"] = _slot(h264=False)
        self.assertFalse(all_h264(ctx))

        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up
        send_caps(ctx)
        send_caps(ctx)  # unchanged: should not send twice
        self.assertEqual(up.q.qsize(), 1)
        self.assertEqual(json.loads(up.q.get_nowait()[1]), {"t": "caps", "h264": False})

        ctx.state["mode"] = "Y"
        send_stream(ctx)
        send_stream(ctx)
        self.assertEqual(up.q.qsize(), 1)
        self.assertEqual(json.loads(up.q.get_nowait()[1]), {"t": "stream", "on": False})

        self.assertTrue(stream_allowed(ctx))
        set_stream_hold(ctx, True)
        self.assertFalse(stream_allowed(ctx))
        set_stream_hold(ctx, False)
        self.assertTrue(stream_allowed(ctx))

        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "Y", "D": "Z", "E": "Z", "L": "X"})
        self.assertFalse(stream_allowed(ctx))
        ctx.chain = None

        class _FakeRunner:
            def __init__(self, phase):
                self.phase = phase

        ctx.test_runner = _FakeRunner("starting")
        self.assertFalse(stream_allowed(ctx))
        ctx.test_runner = _FakeRunner("running")
        self.assertTrue(stream_allowed(ctx))

    def test_send_x_control_send_to_z_and_submit_score(self):
        ctx = GatewayContext()
        self.assertFalse(send_x_control(ctx, {"t": "ping"}))
        submit_score(ctx, {"FYP_PLAYER": "tester"})  # skipped without crashing when down

        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up
        self.assertTrue(send_x_control(ctx, {"t": "ping"}))
        _ = up.q.get_nowait()

        class _PlanRunner:
            plan = type("P", (), {"placement": "all_edge"})()

        ctx.test_runner = _PlanRunner()
        ctx.game.score = 42
        submit_score(ctx, {"FYP_PLAYER": "tester"})
        sent = json.loads(up.q.get_nowait()[1])
        self.assertEqual(sent["id"], "L")
        self.assertEqual(sent["entry"]["name"], "tester")
        self.assertEqual(sent["entry"]["score"], 42)
        self.assertEqual(sent["entry"]["source"], "test")
        self.assertEqual(sent["entry"]["placement"], "all_edge")

        s1, s2 = _slot(), _slot()
        ctx.zs["z1"], ctx.zs["z2"] = s1, s2
        self.assertEqual(send_to_z(ctx, '{"t":"test"}'), 2)
        self.assertEqual(list(s1["ctl"]), ['{"t":"test"}'])
        self.assertTrue(s1["ev"].is_set())
        self.assertTrue(s2["ev"].is_set())


class EdgeYAsyncTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_delay_line_run_clear_backlog_and_error_swallow(self):
        delivered = []
        line = DelayLine("test")
        self.assertFalse(line.put("dropped_when_down"))
        self.assertIsNone(line.forward_summary())

        async def sink(item):
            if item == "fail":
                raise OSError("boom")
            delivered.append(item)

        line.fn = sink
        self.assertTrue(line.put("drop_me"))
        line.clear()
        self.assertTrue(line.q.empty())

        task = asyncio.create_task(line.run())
        try:
            line.put("first")
            line.put("fail")
            line.put("second")
            await asyncio.sleep(0.05)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        self.assertEqual(delivered, ["first", "second"])
        summary = line.forward_summary()
        self.assertIsNotNone(summary)
        self.assertEqual(summary["n"], 3)

        # Backlog overflow (> 2000 items queued) returns False.
        for i in range(2002):
            line.put(i)
        self.assertFalse(line.put("overflow"))

    async def test_lb_timeout_sends_error_when_pending(self):
        ctx = GatewayContext()

        class _FakeWS:
            def __init__(self):
                self.sent = []

            async def send(self, data):
                self.sent.append(json.loads(data))

        ws = _FakeWS()
        ctx.lb_pending[ws] = object()
        await _lb_timeout(ctx, ws, timeout_s=0.01)
        self.assertNotIn(ws, ctx.lb_pending)
        self.assertEqual(len(ws.sent), 1)
        self.assertIn("did not answer", ws.sent[0]["error"])

        # Already answered -> no timeout error sent.
        ws2 = _FakeWS()
        await _lb_timeout(ctx, ws2, timeout_s=0.01)
        self.assertEqual(ws2.sent, [])

    async def test_z_sender_prioritizes_ctl_and_handles_close(self):
        sent = []

        class _ClosingWS:
            async def send(self, data):
                if data == "close":
                    raise ConnectionClosed(None, None)
                sent.append(data)

        slot = _slot()
        slot["queue"].append("frame1")
        slot["ctl"].append("ctl1")
        slot["queue"].append("close")
        slot["ev"].set()
        await z_sender(_ClosingWS(), slot, asyncio.Lock())
        self.assertEqual(sent, ["ctl1", "frame1"])


if __name__ == "__main__":
    unittest.main()
