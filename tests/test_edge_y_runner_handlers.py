"""Unit tests for Edge_Y.runner, Edge_Y.handlers, and y_gateway facade parity."""
from __future__ import annotations

import asyncio
import collections
import json
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import y_gateway
import Edge_Y
from common.pipeline import Chain
from common.testplan import PlanError
from Edge_Y.handlers import (
    _dispatch_dash_command,
    _handle_z_json,
    dash_handler,
    on_x_msg,
    z_handler,
)
from Edge_Y.runner import TestRunner
from Edge_Y.state import GatewayContext
from Edge_Y.transport import DelayLine


def _slot(h264=False):
    return {
        "queue": collections.deque(),
        "ev": asyncio.Event(),
        "h264": h264,
        "ctl": collections.deque(),
    }


def _drain_up(up):
    items = []
    while not up.q.empty():
        items.append(up.q.get_nowait()[1])
    return items


class _FakeWS:
    def __init__(self, incoming=()):
        self._incoming = list(incoming)
        self.sent = []

    async def send(self, data):
        self.sent.append(data)

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for item in self._incoming:
            yield item


class FacadeParityTests(unittest.TestCase):
    def test_y_gateway_facade_exports_edge_y_symbols(self):
        self.assertIs(y_gateway.TestRunner, Edge_Y.TestRunner)
        self.assertIs(y_gateway.DelayLine, Edge_Y.DelayLine)
        self.assertIs(y_gateway.GatewayContext, Edge_Y.GatewayContext)
        self.assertEqual(y_gateway.Y_BUILD, Edge_Y.Y_BUILD)
        self.assertTrue(callable(y_gateway.main))


class EdgeYRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_runner_start_failures_and_set_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = GatewayContext()
            runner = TestRunner(tmp, ctx=ctx)

            plan = runner.set_plan({"name": "smoke", "duration_s": 5})
            self.assertEqual(plan.name, "smoke")
            self.assertEqual(ctx.state["test"]["state"], "idle")

            # Starting without Z connected fails cleanly without mutating idle phase.
            with self.assertRaises(PlanError):
                await runner.start({"name": "no-z", "duration_s": 5})
            self.assertEqual(runner.phase, "idle")

            # Running test blocks set_plan and second start.
            runner.phase = "running"
            with self.assertRaises(PlanError):
                runner.set_plan({"name": "blocked"})
            with self.assertRaises(PlanError):
                await runner.start({"name": "blocked"})

    async def test_runner_full_lifecycle_events_holds_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = GatewayContext()
            ctx.up = DelayLine("up")
            ctx.down = DelayLine("down")
            ctx.up.fn = lambda _d: None
            ctx.down.fn = lambda _d: None
            ctx.zs["z1"] = _slot(h264=True)
            ctx.state["linked"] = True

            runner = TestRunner(tmp, ctx=ctx)
            raw_plan = {
                "name": "lifecycle",
                "warmup_s": 1.0,
                "duration_s": 5.0,
                "workload": "light",
                "mode": "auto",
                "input_pattern": "strafe",
                "placement": "all_cloud",
                "events": [
                    {"at_s": 1.0, "kind": "delay", "delay_ms": 120, "hold_s": 1.0},
                    {"at_s": 1.0, "kind": "mode", "mode": "edge", "hold_s": 1.0},
                    {"at_s": 1.0, "kind": "pattern", "pattern": "circle", "hold_s": 1.0},
                ],
            }
            await runner.start(raw_plan)
            self.assertEqual(runner.phase, "starting")
            self.assertTrue(ctx.stream_hold)
            self.assertEqual(ctx.state["mode_override"], "X")

            # Simulate Z ack
            runner.on_game_start()
            self.assertEqual(runner.phase, "warmup")
            self.assertFalse(ctx.stream_hold)

            runner.on_z_stats({"fps": 59.5, "decode": 1.2, "render": 0.4})
            runner.on_video_ok({"size": [1280, 720], "fps": 60})
            self.assertEqual(runner.video_applied["fps"], 60)

            # Advance past warmup into running, fire events, sample, release holds, finish.
            t0 = runner.measure_start
            runner.tick(now=t0 + 0.1)
            self.assertEqual(runner.phase, "running")

            runner.tick(now=t0 + 1.1)
            self.assertEqual(ctx.state["delay_ms"], 120.0)
            self.assertEqual(ctx.state["mode_override"], "Y")
            self.assertEqual(len(runner.events), 3)
            self.assertGreaterEqual(len(runner.samples), 1)

            # Holds expire after 1.0 s.
            runner.tick(now=t0 + 2.2)
            self.assertEqual(ctx.state["delay_ms"], 0.0)
            self.assertIsNone(ctx.state["mode_override"])

            # Finish at duration.
            runner.tick(now=t0 + 5.1)
            self.assertEqual(runner.phase, "finished")
            self.assertEqual(runner.reason, "duration")
            self.assertIsNotNone(runner.report_paths)
            report = json.loads(Path(runner.report_paths["json"]).read_text(encoding="utf-8"))
            self.assertEqual(report["plan"]["name"], "lifecycle")
            self.assertEqual(report["environment"]["reason"], "duration")
            self.assertIn("y_forward", report["environment"])
            self.assertIn("resources", report["environment"])
            self.assertTrue(Path(runner.report_paths["csv"]).exists())

    async def test_runner_pause_resume_pause_limit_retry_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = GatewayContext()
            ctx.up = DelayLine("up")
            ctx.up.fn = lambda _d: None
            ctx.zs["z1"] = _slot()

            runner = TestRunner(tmp, ctx=ctx)
            await runner.start({"name": "retries", "warmup_s": 0.0, "duration_s": 5.0})

            # After 3.1 s without ack -> re-send start once.
            sent_t = runner.start_sent
            runner.tick(now=sent_t + 3.5)
            self.assertEqual(runner.start_retries, 1)
            self.assertEqual(runner.phase, "starting")

            # After 20.1 s without ack -> fail run & release stream_hold.
            runner.started_mono = sent_t
            runner.tick(now=sent_t + 20.5)
            self.assertEqual(runner.phase, "error")
            self.assertFalse(ctx.stream_hold)
            self.assertIn("did not start", runner.error)

            # Manual pause/resume & PAUSE_LIMIT_S timeout.
            await runner.start({"name": "pause-check", "warmup_s": 0.0, "duration_s": 5.0})
            runner.on_game_start()
            base_measure = runner.measure_start
            runner.tick(now=base_measure + 0.1)
            runner.pause("panel")
            self.assertEqual(runner.phase, "paused")
            self.assertTrue(ctx.paused)
            runner.resume()
            self.assertEqual(runner.phase, "running")
            self.assertGreaterEqual(runner.measure_start, base_measure)

            runner.pause("panel")
            p_start = runner.pause_started
            with mock.patch("Edge_Y.runner.PAUSE_LIMIT_S", 2.0):
                runner.tick(now=p_start + 2.5)
            self.assertEqual(runner.phase, "finished")
            self.assertEqual(runner.reason, "paused timeout")

            # Client-render placement omits codec decode/copy and on_game_over stops cleanly.
            await runner.start(
                {
                    "name": "cli-render",
                    "warmup_s": 0.0,
                    "duration_s": 5.0,
                    "placement": "client_render",
                }
            )
            self.assertEqual(ctx.state["mode_override"], "Z")
            runner.on_game_start()
            ctx.state["z_stats"] = {"fps": 60.0, "decode": 9.9, "copy": 1.1, "render": 2.0}
            samp = runner.sample(0.5)
            self.assertIsNone(samp["z_decode"])
            self.assertIsNone(samp["copy"])
            runner.on_game_over()
            self.assertEqual(runner.phase, "finished")
            self.assertEqual(runner.reason, "game over")

    async def test_runner_stop_and_fail_reset_delay_and_clear_z_queues(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = GatewayContext()
            ctx.up = DelayLine("up")
            ctx.down = DelayLine("down")
            ctx.up.fn = lambda _d: None
            ctx.down.fn = lambda _d: None
            slot = _slot(h264=True)
            ctx.zs["z1"] = slot
            ctx.state["linked"] = True

            runner = TestRunner(tmp, ctx=ctx)
            held_delay_plan = {
                "name": "persistent-delay",
                "warmup_s": 0.0,
                "duration_s": 5.0,
                "placement": "all_cloud",
                "events": [{"at_s": 0.0, "kind": "delay", "delay_ms": 100}],
            }
            await runner.start(held_delay_plan)
            runner.on_game_start()
            t0 = runner.measure_start
            runner.tick(now=t0 + 0.1)
            self.assertEqual(ctx.state["delay_ms"], 100.0)
            self.assertGreater(ctx.up.delay, 0.0)
            self.assertGreater(ctx.down.delay, 0.0)
            slot["queue"].append(b"stale-frame")

            # Finish resets delay lines and drains slot["queue"] while keeping in-run samples.
            runner.tick(now=t0 + 5.1)
            self.assertEqual(runner.phase, "finished")
            self.assertEqual(ctx.state["delay_ms"], 0.0)
            self.assertEqual(ctx.up.delay, 0.0)
            self.assertEqual(ctx.down.delay, 0.0)
            self.assertEqual(len(slot["queue"]), 0)
            report = json.loads(Path(runner.report_paths["json"]).read_text(encoding="utf-8"))
            self.assertTrue(any(s["delay"] == 100.0 for s in report["samples"]))

            # Fail also resets persistent delay lines and drains slot["queue"].
            await runner.start(held_delay_plan)
            runner.on_game_start()
            t1 = runner.measure_start
            runner.tick(now=t1 + 0.1)
            self.assertEqual(ctx.state["delay_ms"], 100.0)
            slot["queue"].append(b"stale-frame-2")
            runner.fail("boom")
            self.assertEqual(runner.phase, "error")
            self.assertEqual(ctx.state["delay_ms"], 0.0)
            self.assertEqual(ctx.up.delay, 0.0)
            self.assertEqual(ctx.down.delay, 0.0)
            self.assertEqual(len(slot["queue"]), 0)


class EdgeYHandlersTests(unittest.IsolatedAsyncioTestCase):
    async def test_on_x_msg_binary_and_json_paths(self):
        ctx = GatewayContext()
        up = DelayLine("up")
        up.fn = lambda _d: None
        ctx.up = up
        slot = _slot(h264=True)
        ctx.zs["z1"] = slot
        ctx.game.tick = 10

        # Binary X frame forwarded monotonically when mode == "X"
        await on_x_msg(ctx, b"X" + struct.pack("!II", 8, 1) + b"jpgbytes")
        self.assertEqual(ctx.last_fwd, 8)
        self.assertEqual(ctx.state["lag"], 2)
        self.assertEqual(len(slot["queue"]), 1)

        # Older tick ignored
        await on_x_msg(ctx, b"x\x01" + struct.pack("!II", 7, 2) + b"nal")
        self.assertEqual(len(slot["queue"]), 1)

        # Client_render drops X pixel frames
        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "Y", "D": "Z", "E": "Z", "L": "X"})
        await on_x_msg(ctx, b"X" + struct.pack("!II", 12, 3) + b"ignored")
        self.assertEqual(len(slot["queue"]), 1)
        ctx.chain = None

        # Pong updates RTT EMA
        with mock.patch("Edge_Y.handlers.time.monotonic", return_value=10.1):
            await on_x_msg(ctx, json.dumps({"t": "pong", "ts": 10.0}))
        self.assertAlmostEqual(ctx.state["rtt"], 100.0, places=1)

        # need_snap sends snapshot upstream
        await on_x_msg(ctx, json.dumps({"t": "need_snap"}))
        self.assertEqual(json.loads(_drain_up(up)[0])["t"], "snap")

        # task_result L clears lb_pending and forwards leaderboard
        ws_waiter = _FakeWS()
        dummy_task = asyncio.create_task(asyncio.sleep(10))
        ctx.lb_pending[ws_waiter] = dummy_task
        await on_x_msg(
            ctx,
            json.dumps({"t": "task_result", "id": "L", "ok": True, "rows": [{"score": 5}]}),
        )
        await asyncio.gather(dummy_task, return_exceptions=True)
        self.assertTrue(dummy_task.cancelled())
        self.assertEqual(ctx.state["leaderboard"], [{"score": 5}])

        await on_x_msg(
            ctx,
            json.dumps({"t": "task_result", "id": "L", "ok": False, "error": "down"}),
        )
        self.assertIn("error", json.loads(slot["queue"].popleft()))

        # video_ok updates runner and notifies Z stride
        runner = TestRunner(tempfile.gettempdir(), ctx=ctx)
        ctx.test_runner = runner
        await on_x_msg(
            ctx,
            json.dumps({"t": "video_ok", "size": [1280, 720], "stream_every": 2}),
        )
        self.assertEqual(runner.video_applied["stream_every"], 2)
        self.assertEqual(json.loads(slot["ctl"].popleft())["n"], 2)

        # x_stats & placement_ok & error placement
        await on_x_msg(
            ctx,
            json.dumps({"t": "x_stats", "encode_p50": 3.2, "chain": {"stalls": 0}}),
        )
        self.assertEqual(ctx.state["x_stats"]["encode_p50"], 3.2)
        self.assertEqual(ctx.state["x_channels"]["stalls"], 0)

        await on_x_msg(
            ctx,
            json.dumps({"t": "placement_ok", "tasks": {"A": "X"}, "x": "abc", "custom": True}),
        )
        self.assertTrue(ctx.state["placement_applied"])
        await on_x_msg(ctx, json.dumps({"t": "error", "command": "placement", "message": "nope"}))
        self.assertFalse(ctx.state["placement_applied"])

        # Bad stage message is tolerated without crashing
        ctx.chain = Chain({"A": "Y", "B": "Y", "C": "Y", "D": "Y", "E": "Y", "L": "X"})
        await on_x_msg(ctx, json.dumps({"t": "stage", "stage": "BAD"}))

        # game_over stops runner
        runner.phase = "running"
        await on_x_msg(ctx, json.dumps({"t": "game_over", "score": 9}))
        self.assertEqual(runner.phase, "finished")

    async def test_dash_handler_commands_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = GatewayContext()
            ctx.up = DelayLine("up")
            ctx.up.fn = lambda _d: None
            runner = TestRunner(tmp, ctx=ctx)
            ctx.test_runner = runner

            ws = _FakeWS(
                incoming=[
                    "not-json",
                    json.dumps({"cmd": "hello"}),
                    json.dumps({"delay_ms": 80}),
                    json.dumps({"cmd": "unknown_cmd"}),
                ]
            )
            await dash_handler(ctx, ws)
            self.assertEqual(ctx.state["delay_ms"], 80.0)
            self.assertEqual(ctx.state["panels"], 0)
            msgs = [json.loads(m) for m in ws.sent]
            self.assertEqual(msgs[0]["t"], "hello")
            self.assertTrue(any(m.get("t") == "error" and m.get("command") == "unknown_cmd" for m in msgs))

            # Direct dispatch checks
            ws2 = _FakeWS()
            await _dispatch_dash_command(ctx, ws2, "placement", {"pattern": "legacy"}, report_dir=tmp)
            self.assertIsNone(ctx.chain)
            await _dispatch_dash_command(ctx, ws2, "x_video", {"preset": "A1"}, report_dir=tmp)
            with self.assertRaises(ValueError):
                await _dispatch_dash_command(ctx, ws2, "x_video", {"preset": "NOPE"}, report_dir=tmp)
            with self.assertRaises(RuntimeError):
                await _dispatch_dash_command(ctx, ws2, "display", {"mode": "auto"}, report_dir=tmp)
            with self.assertRaises(ValueError):
                await _dispatch_dash_command(ctx, ws2, "video", {"target": "z"}, report_dir=tmp)

            ctx.zs["z1"] = _slot()
            await _dispatch_dash_command(ctx, ws2, "display", {"mode": "fixed", "size": [800, 600]}, report_dir=tmp)
            self.assertEqual(json.loads(ctx.zs["z1"]["ctl"].popleft())["t"], "display")

            ctx.up.fn = None
            with self.assertRaises(RuntimeError):
                await _dispatch_dash_command(ctx, ws2, "x_stats", {"on": True}, report_dir=tmp)
            with self.assertRaises(RuntimeError):
                await _dispatch_dash_command(ctx, ws2, "x_stop", {}, report_dir=tmp)

    async def test_z_handler_and_json_messages(self):
        ctx = GatewayContext()
        ctx.up = DelayLine("up")
        ctx.up.fn = lambda _d: None

        ws = _FakeWS(
            incoming=[
                json.dumps({"t": "hello", "h264": True}),
                json.dumps({"t": "version"}),
                json.dumps({"t": "leaderboard_get", "top": 5}),
                json.dumps(
                    {
                        "t": "start",
                        "workload": "light",
                        "seed": 42,
                        "config": {"bad_cfg": 1},
                    }
                ),
                json.dumps(
                    {
                        "keys": "w ",
                        "n": 3,
                        "e2e": 14.5,
                        "rzy": 3.0,
                        "fps": 60.0,
                        "decode": 1.1,
                        "render": 0.4,
                        "want_idr": True,
                        "pts": 12.34,
                    }
                ),
            ]
        )
        await z_handler(ctx, ws)
        # Disconnected cleanly: keys cleared, playing False, slot popped.
        self.assertEqual(ctx.zs, {})
        self.assertFalse(ctx.state["z_connected"])
        self.assertFalse(ctx.state["playing"])
        self.assertEqual(ctx.inp["keys"], "")
        self.assertEqual(ctx.state["e2e"], 14.5)
        self.assertTrue(ctx.inp["latch"])

        # Confirm version and pong replies were written to ws.
        replies = [json.loads(r) for r in ws.sent]
        self.assertTrue(any(r.get("t") == "version" for r in replies))
        self.assertTrue(any(r.get("t") == "pong" and r.get("ts") == 12.34 for r in replies))

        # Direct pause/resume and leaderboard when X unlinked.
        slot = _slot()
        lock = asyncio.Lock()
        ctx.up.fn = None
        await _handle_z_json(ctx, ws, slot, lock, {"t": "pause"})
        self.assertTrue(ctx.paused)
        await _handle_z_json(ctx, ws, slot, lock, {"t": "resume"})
        self.assertFalse(ctx.paused)
        await _handle_z_json(ctx, ws, slot, lock, {"t": "leaderboard_get"})
        self.assertIn("not linked", json.loads(ws.sent[-1])["error"])


if __name__ == "__main__":
    unittest.main()
