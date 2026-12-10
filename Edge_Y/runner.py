"""Measurement TestRunner lifecycle, event scheduling, sampling, and report output."""
from __future__ import annotations

import json
import sys
import time

from common import config as C
from common import graph as graph_mod
from common import pipeline as P
from common import report as report_mod
from common.build import commit as build_commit
from common.pipeline import Chain, ChannelStats
from common.placement import (
    CLIENT_TIER,
    client_render as placement_client_render,
    describe as describe_placement,
    edge_pipeline,
    remote_ab as placement_remote_ab,
    render_tier,
)
from common.testplan import MODE_OVERRIDE, PlanError, TestPlan
from Edge_Y.state import (
    CLIENT_RENDER_PATTERN,
    PAUSE_LIMIT_S,
    PIXELS_RAW,
    SAFE_TESTS,
    GatewayContext,
    set_delay,
    video_override,
)
from Edge_Y.stream import apply_y_video, update_mode
from Edge_Y.transport import send_stream, send_to_z, send_x_control, set_stream_hold
from game.settings import SAFE_TEST_CONFIG


class TestRunner:
    """One measurement run: plan clock, timeline events, samples and report."""

    def __init__(self, directory, ctx: GatewayContext | None = None):
        self.directory = directory
        self.ctx = GatewayContext() if ctx is None else ctx
        self.plan = None
        self.phase = "idle"
        self.started_at = None
        self.started_mono = None
        self.measure_start = None
        self.finished_at = None
        self.finished_elapsed = 0.0
        self.report_id = None
        self.report_paths = None
        self.samples = []
        self.events = []
        self.applied = set()
        self.pause_started = None
        self.paused_total = 0.0
        self.last_sample = 0.0
        self.error = ""
        self.hold_actions = []
        self.reason = ""
        self.video_requested = None
        self.video_applied = None
        self.video_applied_y = None
        self.start_payload = None
        self.start_sent = None
        self.start_retries = 0

    def _mode_override(self):
        """Render tier: the placement's D tier when it is not legacy (WS3.1)."""
        plan = self.plan
        if plan is None:
            return None
        table = plan.placement_table()
        if table is not None and plan.mode == "auto":
            if plan.placement == "custom":
                return Chain(table).stream_tier
            return render_tier(table)
        return plan.mode_override()

    def _elapsed(self):
        if self.measure_start is None:
            return 0.0
        if self.phase == "finished":
            return max(0.0, self.finished_elapsed)
        if self.phase == "paused" and self.pause_started is not None:
            return max(0.0, self.pause_started - self.measure_start)
        return max(0.0, time.monotonic() - self.measure_start)

    def snapshot(self):
        """Return a JSON-serializable summary of current test state for the panel."""
        now = time.monotonic()
        ctx = self.ctx
        plan = self.plan
        elapsed = self._elapsed()
        warmup_left = 0.0
        if self.phase == "warmup" and self.measure_start is not None:
            warmup_left = max(0.0, self.measure_start - now)
        next_event = None
        if plan is not None:
            for index, event in enumerate(plan.sorted_events()):
                if index not in self.applied:
                    next_event = {
                        "at_s": round(event.at_s, 2),
                        "kind": event.kind,
                        "value": event.value(),
                        "label": event.label(),
                    }
                    break
        duration = plan.duration_s if plan else 0.0
        return {
            "state": self.phase,
            "name": plan.name if plan else "",
            "warmup_s": plan.warmup_s if plan else 0.0,
            "duration_s": duration,
            "elapsed_s": round(0.0 if self.phase == "warmup" else elapsed, 2),
            "warmup_left_s": round(warmup_left, 2),
            "remaining_s": round(max(0.0, duration - elapsed), 2),
            "progress": round(min(1.0, elapsed / duration), 3) if duration else 0.0,
            "mode": ctx.state.get("mode"),
            "mode_override": ctx.state.get("mode_override"),
            "pattern": plan.input_pattern if plan else "",
            "video_preset": plan.video_preset if plan else "",
            "next_event": next_event,
            "events": list(self.events),
            "report_id": self.report_id,
            "error": self.error,
        }

    def set_plan(self, raw):
        """Validate and load a plan without starting execution."""
        plan = TestPlan.from_dict(raw or {})
        if self.phase in ("starting", "warmup", "running", "paused"):
            raise PlanError("a test is already running")
        self.plan = plan
        self.ctx.state["test"] = self.snapshot()
        return plan

    async def _apply_plan_video(self, plan):
        """Apply X/Y video presets, per-tier overrides, and campaign freeze settings."""
        ctx = self.ctx
        self.video_requested = plan.video_command()
        self.video_applied = None
        self.video_applied_y = None
        if ctx.state.get("linked"):
            if self.video_requested is not None:
                send_x_control(ctx, self.video_requested)
                print(f"[{time.strftime('%X')}] test: X video preset {plan.video_preset}")
            send_x_control(ctx, {"t": "stats", "on": True})
        else:
            print(
                f"[{time.strftime('%X')}] test: Cloud X not linked; "
                f"video preset {plan.video_preset} recorded only"
            )
        frozen = video_override()
        if frozen:
            print(f"[{time.strftime('%X')}] test: frozen video {frozen}")
        y_block = {**plan.y_video, **frozen}
        x_block = {**plan.x_video, **frozen}
        if y_block:
            applied = await apply_y_video(ctx, y_block)
            if applied.get("error"):
                print(
                    f"[{time.strftime('%X')}] test: Y video not applied: "
                    f"{applied['error']}"
                )
            else:
                self.video_applied_y = dict(applied)
        if x_block:
            if send_x_control(ctx, {"t": "video", **x_block}):
                print(
                    f"[{time.strftime('%X')}] test: X video requested "
                    f"{x_block.get('size')} @ {x_block.get('fps')}"
                )
            else:
                print(
                    f"[{time.strftime('%X')}] test: X video not applied "
                    f"(Cloud X is not linked)"
                )

    def _apply_plan_placement(self, plan):
        """Configure X/Y/Z task placement, custom chains, and render-tier pinning."""
        ctx = self.ctx
        table = plan.placement_table()
        ctx.state["placement"] = table or {}
        ctx.state["placement_pattern"] = plan.placement
        ctx.state["placement_applied"] = False
        ctx.state["chain_warning"] = ""
        ctx.chain_gate.reset()
        ctx.chain_ticks.clear()
        ctx.state["edge_only"] = edge_pipeline(table)
        ctx.state["remote_ab"] = placement_remote_ab(table) and not ctx.state["edge_only"]
        custom = plan.placement in ("custom", CLIENT_RENDER_PATTERN) and table is not None
        ctx.chain = Chain(table) if custom else None
        ctx.chain_stats = ChannelStats()
        ctx.state["channels"] = {}
        ctx.state["x_channels"] = {}
        ctx.state["stalls"] = 0
        ctx.state["chain_ticks_s"] = None
        ctx.state["chain_inflight"] = False
        if custom:
            ctx.state["edge_only"] = False
            ctx.state["remote_ab"] = False
            ctx.state["chain"] = ctx.chain.pattern
            ctx.state["chain_crossings"] = len(ctx.chain.crossings)
            ctx.state["chain_desc"] = ctx.chain.describe()
            print(
                f"[{time.strftime('%X')}] test: "
                f"{'client_render' if placement_client_render(table) else 'custom'} "
                f"chain {ctx.chain.describe()}"
            )
        else:
            ctx.state["chain"] = {}
            ctx.state["chain_crossings"] = 0
            ctx.state["chain_desc"] = ""
        send_to_z(ctx, P.stride_message("x", 0 if custom else C.X_STREAM_EVERY))
        send_to_z(ctx, P.stride_message("y", 0 if custom else C.Y_STREAM_EVERY))
        if table is None:
            print(f"[{time.strftime('%X')}] test: placement legacy (whole-pipeline)")
        elif ctx.state.get("linked"):
            tasks = dict(table)
            if placement_client_render(table):
                # Older Cloud X builds do not recognize tier "Z", so map A-E to Y
                # so X stops encoding and stays idle while keeping L on X.
                tasks = {
                    stage: ("X" if stage == "L" else "Y")
                    for stage in ("A", "B", "C", "D", "E", "L")
                }
            control = {"t": "placement", "tasks": tasks}
            if custom:
                control["custom"] = True
            send_x_control(ctx, control)
            print(
                f"[{time.strftime('%X')}] test: placement {plan.placement} "
                f"({describe_placement(table)})"
            )
        else:
            print(
                f"[{time.strftime('%X')}] test: Cloud X not linked; "
                f"placement {plan.placement} recorded only"
            )
        if table is not None and plan.mode == "auto":
            ctx.state["mode_override"] = (
                ctx.chain.stream_tier if custom else render_tier(table)
            )
            update_mode(ctx)
            send_stream(ctx)
            print(
                f"[{time.strftime('%X')}] test: rendering pinned to "
                f"{ctx.state['mode_override']} by the placement"
            )

    def _reset_run_metrics(self):
        """Re-base samplers and clear per-run metric caches before start."""
        ctx = self.ctx
        ctx.resources.reset()
        ctx.machine.reset()
        ctx.stream_stats.update(drops=0, queue_max=0, idr=0)
        for line in (ctx.up, ctx.down):
            if line is not None:
                line.forward.clear()
        ctx.state["cpu_y"] = 0.0
        ctx.state["x_stats"] = {}
        ctx.state["z_stats"] = {}
        ctx.state["task_stats"] = {}
        ctx.state["x_fps"] = 0.0
        ctx.state["y_frame_kb"] = 0.0
        ctx.y_frame_sizes.clear()
        ctx.task_stats.reset()
        send_to_z(ctx, json.dumps({"t": "reset_resources"}))
        send_x_control(ctx, {"t": "reset_resources"})

    def _apply_plan_overdraw(self, plan):
        """Apply Y and client raster overdraw multipliers and notify peers."""
        ctx = self.ctx
        try:
            from game.render import set_overdraw

            applied_overdraw = set_overdraw(plan.render_overdraw)
        except Exception as exc:
            print(f"[{time.strftime('%X')}] render overdraw not applied: {exc!r}")
            applied_overdraw = 1
        ctx.state["render_overdraw"] = applied_overdraw
        send_x_control(ctx, {"t": "render", "overdraw": applied_overdraw})
        client_overdraw = int(getattr(plan, "client_overdraw", 1) or 1)
        if client_overdraw == 1:
            client_overdraw = applied_overdraw
        ctx.state["client_overdraw"] = client_overdraw
        send_to_z(ctx, json.dumps({"t": "render", "overdraw": client_overdraw}))
        if applied_overdraw != 1 or client_overdraw != 1:
            print(
                f"[{time.strftime('%X')}] test: render overdraw Y x{applied_overdraw}"
                f", client x{client_overdraw}"
            )

    async def start(self, raw):
        """Validate ``raw`` plan, configure tiers, and initiate test handshake with Z."""
        ctx = self.ctx
        plan = TestPlan.from_dict(raw or {})
        if self.phase in ("starting", "warmup", "running", "paused"):
            raise PlanError("a test is already running")
        if not ctx.zs:
            raise PlanError("no End Z is connected")
        self.plan = plan
        self.phase = "starting"
        self.error = ""
        self.samples = []
        self.events = []
        self.applied = set()
        self.hold_actions = []
        self.pause_started = None
        self.paused_total = 0.0
        self.last_sample = 0.0
        self.finished_elapsed = 0.0
        self.started_at = time.time()
        self.started_mono = time.monotonic()
        self.measure_start = None
        self.finished_at = None
        self.reason = ""
        self.report_paths = None
        self.report_id = report_mod.new_id()
        ctx.paused = False
        ctx.offload_window.clear()
        ctx.offload.update(n=0, bytes=0, kb_s=0.0, total=0)
        ctx.state["offload"] = dict(ctx.offload)
        ctx.state["paused"] = False
        ctx.state["mode_override"] = self._mode_override()
        set_delay(ctx, 0)
        update_mode(ctx)
        send_stream(ctx)
        await self._apply_plan_video(plan)
        self._apply_plan_placement(plan)
        payload = {
            "t": "test",
            "cmd": "start",
            "workload": plan.workload,
            "seed": plan.seed,
            "pattern": plan.input_pattern,
            "plan": plan.name,
        }
        if SAFE_TESTS:
            payload["safe"] = SAFE_TEST_CONFIG
        self._reset_run_metrics()
        self._apply_plan_overdraw(plan)
        # Hold frames before queueing start so Z receives start without video backlog.
        set_stream_hold(ctx, True)
        self.start_payload = payload
        self.start_sent = time.monotonic()
        self.start_retries = 0
        if not send_to_z(ctx, json.dumps(payload)):
            self.phase = "error"
            self.error = (
                "End Z is not reachable - start Z in test mode (FYP_TEST=1) and retry"
            )
            ctx.state["test"] = self.snapshot()
            raise PlanError(self.error)
        ctx.state["test"] = self.snapshot()
        print(
            f"[{time.strftime('%X')}] test start: {plan.name} "
            f"({plan.warmup_s:g}+{plan.duration_s:g}s, {plan.workload}, "
            f"mode {plan.mode}, input {plan.input_pattern})"
        )
        return plan

    def on_game_start(self):
        """Release stream hold and begin warmup once Z acknowledges test start."""
        ctx = self.ctx
        if self.plan is None:
            return
        set_stream_hold(ctx, False)
        if self.phase not in ("starting", "warmup"):
            return
        if self.measure_start is not None:
            return
        now = time.monotonic()
        self.measure_start = now + self.plan.warmup_s
        self.phase = "warmup"
        self.started_mono = now
        self.last_sample = 0.0
        ctx.state["mode_override"] = self._mode_override()
        update_mode(ctx)
        send_stream(ctx)
        ctx.state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test warm-up {self.plan.warmup_s:g}s")

    def tick(self, now=None):
        """Advance test state machine, start retries, scheduled events, and sampling."""
        ctx = self.ctx
        now = time.monotonic() if now is None else now
        self.apply_holds(now)
        if self.phase == "starting":
            if (
                self.start_payload is not None
                and self.start_sent is not None
                and self.start_retries < 1
                and now - self.start_sent > 3.0
            ):
                self.start_retries += 1
                self.start_sent = now
                if send_to_z(ctx, json.dumps(self.start_payload)):
                    print(f"[{time.strftime('%X')}] test: re-sent start (no ack yet)")
            if self.started_mono is not None and now - self.started_mono > 20.0:
                self.fail(
                    "End Z did not start the match (no ack in 20 s; "
                    "is the client still draining a stream backlog?)"
                )
            ctx.state["test"] = self.snapshot()
            return
        if self.phase == "warmup":
            if self.measure_start is not None and now >= self.measure_start:
                self.phase = "running"
                self.last_sample = 0.0
                self.apply_due(0.0, now)
            ctx.state["test"] = self.snapshot()
            return
        if self.phase == "paused":
            if (
                self.pause_started is not None
                and now - self.pause_started > PAUSE_LIMIT_S
            ):
                print(
                    f"[{time.strftime('%X')}] test paused for more than "
                    f"{PAUSE_LIMIT_S:g}s; finishing the run"
                )
                self.finish(reason="paused timeout")
                return
            ctx.state["test"] = self.snapshot()
            return
        if self.phase != "running":
            ctx.state["test"] = self.snapshot()
            return
        elapsed = max(0.0, now - self.measure_start)
        self.apply_due(elapsed, now)
        if self.phase != "running":
            ctx.state["test"] = self.snapshot()
            return
        if now - self.last_sample >= 0.2:
            self.last_sample = now
            self.samples.append(self.sample(elapsed))
        if elapsed >= self.plan.duration_s:
            self.finish()
            return
        ctx.state["test"] = self.snapshot()

    def apply_due(self, elapsed, now):
        """Trigger timeline events whose scheduled time has arrived."""
        ctx = self.ctx
        if self.plan is None:
            return
        for index, event in enumerate(self.plan.sorted_events()):
            if index in self.applied or event.at_s > elapsed + 1e-6:
                continue
            self.applied.add(index)
            self.events.append(
                {
                    "elapsed_s": round(elapsed, 2),
                    "wall": round(time.time(), 3),
                    **event.to_dict(),
                }
            )
            if event.kind == "delay":
                set_delay(ctx, event.delay_ms)
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "delay", 0))
            elif event.kind == "mode":
                ctx.state["mode_override"] = MODE_OVERRIDE.get(event.mode)
                update_mode(ctx)
                send_stream(ctx)
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "mode", None))
            elif event.kind == "pattern":
                send_to_z(
                    ctx, json.dumps({"t": "test", "cmd": "pattern", "pattern": event.pattern})
                )
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "pattern", None))
            elif event.kind == "pause":
                self.pause("timeline")
                if event.hold_s is not None:
                    self.hold_actions.append((now + event.hold_s, "resume", None))
                break
            print(f"[{time.strftime('%X')}] test event: {event.label()} at {elapsed:g}s")

    def apply_holds(self, now):
        """Restore settings or resume once scheduled hold durations expire."""
        ctx = self.ctx
        remaining = []
        for due, kind, value in self.hold_actions:
            if now < due:
                remaining.append((due, kind, value))
                continue
            if kind == "delay":
                set_delay(ctx, 0)
            elif kind == "mode":
                ctx.state["mode_override"] = (
                    self.plan.mode_override() if self.plan else None
                )
                update_mode(ctx)
                send_stream(ctx)
            elif kind == "pattern":
                if self.plan is not None:
                    send_to_z(
                        ctx,
                        json.dumps(
                            {
                                "t": "test",
                                "cmd": "pattern",
                                "pattern": self.plan.input_pattern,
                            }
                        ),
                    )
            elif kind == "resume":
                self.resume()
        self.hold_actions = remaining

    def resource_summary(self):
        """WS5 G: per-tier CPU/memory at the end of the run."""
        ctx = self.ctx
        x_stats = ctx.state.get("x_stats") or {}
        z_stats = ctx.state.get("z_stats") or {}
        mine = ctx.resources.summary()
        return {
            "y": {**mine, "logical_cpus": mine.get("cpus"), "role": "edge (Y)"},
            "x": {
                "cpu_avg": x_stats.get("cpu_avg"),
                "cpu_peak": x_stats.get("cpu_peak"),
                "rss_peak": x_stats.get("rss_peak") or x_stats.get("rss_mb"),
                "logical_cpus": x_stats.get("cpus"),
                "encoder": x_stats.get("encoder"),
                "role": "cloud (X)",
            },
            "z": {
                "cpu_avg": z_stats.get("cpu"),
                "rss": z_stats.get("rss"),
                "present_ms": z_stats.get("present"),
                "logical_cpus": ctx.state.get("z_cpus"),
                "decoder": ctx.state.get("z_decoder"),
                "role": "client (Z)",
            },
        }

    def sample(self, elapsed):
        """Capture one 5 Hz telemetry sample dict."""
        ctx = self.ctx
        z_stats = ctx.state.get("z_stats") or {}
        x_stats = ctx.state.get("x_stats") or {}
        game_state = ctx.state.get("game") or {}
        y_res = ctx.resources.sample()
        ctx.machine.sample()
        streaming = not (
            ctx.chain is not None and ctx.chain.owner("D") == CLIENT_TIER
        )
        return {
            "t": round(elapsed, 2),
            "wall": round(time.time(), 3),
            "phase": self.phase,
            "mode": ctx.state.get("mode"),
            "paused": self.phase == "paused",
            "rtt": round(float(ctx.state.get("rtt", 0.0)), 1),
            "delay": round(float(ctx.state.get("delay_ms", 0.0)), 1),
            "e2e": round(float(ctx.state.get("e2e", 0.0)), 1),
            "e2e_raw": round(float(ctx.state.get("e2e_raw", 0.0)), 1),
            "rtt_zy": round(float(ctx.state.get("rtt_zy", 0.0)), 1),
            "x_fps": round(float(ctx.state.get("x_fps", 0.0)), 1),
            "y_fps": round(float(ctx.state.get("y_fps", 0.0)), 1),
            "z_fps": round(float(z_stats.get("fps", 0.0)), 1),
            "x_encode": x_stats.get("encode_p50"),
            "x_encode_p95": x_stats.get("encode_p95"),
            "x_kf": x_stats.get("keyframes_s"),
            "frame_kb": (
                x_stats.get("frame_kb")
                if ctx.state.get("mode") == "X"
                else ctx.state.get("y_frame_kb")
            ),
            "z_decode": (
                round(float(z_stats.get("decode", 0.0)), 1) if streaming else None
            ),
            "z_render": round(float(z_stats.get("render", 0.0)), 1),
            "copy": z_stats.get("copy") if streaming else None,
            "cpu_x": x_stats.get("cpu_avg"),
            "cpu_y": y_res.get("cpu_avg"),
            "cpu_z": z_stats.get("cpu"),
            "rss_x": x_stats.get("rss_mb"),
            "rss_y": y_res.get("rss_mb"),
            "rss_z": z_stats.get("rss"),
            "present": z_stats.get("present"),
            "tick": int(game_state.get("tick", 0)),
            "score": int(game_state.get("score", 0)),
            "hp": int(game_state.get("hp", 0)),
        }

    def pause(self, reason="panel"):
        """Pause simulation and test clock during warmup or running phases."""
        ctx = self.ctx
        if self.phase not in ("warmup", "running"):
            return
        if self.phase == "paused":
            return
        self.phase = "paused"
        self.pause_started = time.monotonic()
        ctx.paused = True
        ctx.state["paused"] = True
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "pause"}))
        send_to_z(ctx, json.dumps({"t": "test", "cmd": "pause"}))
        ctx.state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test paused ({reason})")

    def resume(self):
        """Resume a paused run, shifting measure_start by the held duration."""
        ctx = self.ctx
        if self.phase != "paused":
            return
        now = time.monotonic()
        held = max(0.0, now - (self.pause_started or now))
        self.paused_total += held
        if self.measure_start is not None:
            self.measure_start += held
        ctx.paused = False
        ctx.state["paused"] = False
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "resume"}))
        send_to_z(ctx, json.dumps({"t": "test", "cmd": "resume"}))
        self.pause_started = None
        self.phase = (
            "warmup"
            if self.measure_start is not None and now < self.measure_start
            else "running"
        )
        ctx.state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test resumed")

    def stop(self, reason="panel"):
        """Stop an active test and persist its report."""
        ctx = self.ctx
        if self.phase in ("idle", "finished", "error"):
            return
        self.finished_elapsed = self._elapsed()
        self.phase = "finished"
        self.finished_at = time.time()
        self.reason = reason
        ctx.paused = False
        ctx.state["paused"] = False
        ctx.state["playing"] = False
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "pause"}))
        send_x_control(ctx, {"t": "stats", "on": False})
        send_to_z(ctx, json.dumps({"t": "test", "cmd": "stop"}))
        self.write_report(reason)
        set_delay(ctx, 0)
        for slot in ctx.zs.values():
            slot["queue"].clear()
        ctx.state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test finished ({reason})")

    def finish(self, reason="duration"):
        """Release any frame hold and finalize a completed run."""
        set_stream_hold(self.ctx, False)
        if self.phase == "running":
            self.finished_elapsed = max(0.0, time.monotonic() - self.measure_start)
        self.stop(reason)

    def fail(self, message):
        """Abort the active run with an error message and write its report."""
        ctx = self.ctx
        set_stream_hold(ctx, False)
        self.error = str(message)
        self.phase = "error"
        self.finished_at = time.time()
        self.reason = "error"
        ctx.paused = False
        ctx.state["paused"] = False
        ctx.state["playing"] = False
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "pause"}))
        send_to_z(ctx, json.dumps({"t": "test", "cmd": "stop"}))
        self.write_report("error")
        set_delay(ctx, 0)
        for slot in ctx.zs.values():
            slot["queue"].clear()
        ctx.state["test"] = self.snapshot()
        print(f"[{time.strftime('%X')}] test error: {self.error}")

    def _build_report_environment(self, reason):
        """Construct the ``environment`` metadata block for report persistence."""
        ctx = self.ctx
        environment = {
            "reason": reason,
            "error": self.error or "",
            "thresholds": {
                "high_ms": C.HIGH_MS,
                "low_ms": C.LOW_MS,
                "bad_count": C.BAD_COUNT,
                "recover_s": C.RECOVER_S,
            },
            "y_version": sys.version.split()[0],
            "builds": {
                "y": build_commit(),
                "x": (ctx.state.get("x_stats") or {}).get("build"),
                "z": ctx.state.get("z_build"),
            },
            "video_preset": self.plan.video_preset,
            "video_runtime": (
                "applied (WS2.3)" if self.video_applied else "current (fixed)"
            ),
            "video_applied": self.video_applied,
            "video_requested": self.video_requested,
            "video_applied_y": self.video_applied_y,
            "z_display": ctx.state.get("z_display") or {},
            "z_foreground": ctx.state.get("z_focus"),
            "e2e_censored": ctx.state.get("z_censored"),
            "y_stream": dict(ctx.stream_stats),
            "x_send_wait": (ctx.state.get("x_stats") or {}).get("send_wait_ms"),
            "y_forward": {
                "up": ctx.up.forward_summary() if ctx.up is not None else None,
                "down": ctx.down.forward_summary() if ctx.down is not None else None,
            },
            "rtt_method": "in-band (shares the X<->Y link with the video)",
            "resources": self.resource_summary(),
            "machine": {
                "y": ctx.machine.summary(),
                "x": (ctx.state.get("x_stats") or {}).get("machine"),
                "z": (ctx.state.get("z_stats") or {}).get("machine"),
            },
            "codecs": {
                "x": (ctx.state.get("x_stats") or {}).get("encoder"),
                "y": (
                    ctx.y_encoder.name
                    if ctx.y_encoder is not None
                    else ("jpeg" if C.Y_CODEC == "jpeg" else None)
                ),
                "z": ctx.state.get("z_decoder"),
            },
            "placement": self.plan.placement,
            "placement_table": ctx.state.get("placement") or {},
            "placement_applied": ctx.state.get("placement_applied", False),
            "task_stats": ctx.state.get("task_stats") or {},
            "offload": dict(ctx.offload),
            "paused_s": round(self.paused_total, 2),
            "game_config": getattr(ctx.game, "config", None),
            "mode_final": ctx.state.get("mode"),
            "render_overdraw": ctx.state.get("render_overdraw", 1),
            "client_overdraw": ctx.state.get("client_overdraw", 1),
            "frame_kb": {
                "x": (ctx.state.get("x_stats") or {}).get("frame_kb"),
                "y": ctx.state.get("y_frame_kb"),
            },
        }
        channels = ctx.state.get("channels") or {}
        x_channels = ctx.state.get("x_channels") or {}
        pixels_fmt = (
            P.pixel_format(raw=PIXELS_RAW, quality=C.Y_QUALITY)
            if ctx.chain is not None and ctx.chain.pixel_channel
            else None
        )
        encode_fps = None
        if ctx.chain is not None:
            encode_fps = (
                (channels.get("encode_frames") or 0)
                + (x_channels.get("encode_frames") or 0)
            ) / max(0.001, self._elapsed() + self.plan.warmup_s)
        ticks_per_s, tick_backwards = P.tick_stats(self.samples)
        environment.update(
            P.report_fields(
                channels,
                x_channels,
                ctx.chain,
                pixels_fmt,
                encode_fps,
                ticks_per_s=ticks_per_s,
                tick_backwards=tick_backwards,
                chain_timeouts=ctx.chain_gate.timeouts,
            )
        )
        return environment

    def write_report(self, reason):
        """Serialize JSON/CSV report and graph PNG for the completed run."""
        if self.plan is None or self.report_id is None:
            return None
        ended = self.finished_at or time.time()
        started = self.started_at or ended
        environment = self._build_report_environment(reason)
        try:
            report = report_mod.build(
                self.plan,
                started,
                ended,
                self.samples,
                self.events,
                environment,
                report_id=self.report_id,
            )
            self.report_paths = report_mod.write(self.directory, report)
            try:
                graph_mod.png(report, self.report_paths["png"])
            except Exception as exc:
                print(f"[{time.strftime('%X')}] graph failed: {exc!r}")
            self.ctx.state["reports"] = report_mod.list_reports(self.directory)
            print(
                f"[{time.strftime('%X')}] test report: {self.report_paths['json']}"
            )
            return report
        except Exception as exc:
            self.error = f"could not write report: {exc!r}"
            print(self.error)
            return None

    def on_z_stats(self, stats):
        """Update cached End Z stats (kept as direct hook for callers/tests)."""
        self.ctx.state["z_stats"] = dict(stats)
        if self.phase in ("starting", "warmup", "running", "paused"):
            self.ctx.state["test"] = self.snapshot()

    def on_video_ok(self, applied):
        """Cloud X confirmed a runtime video preset (WS2.3)."""
        self.video_applied = dict(applied or {})

    def on_game_over(self):
        """End an active test run when the match finishes."""
        if self.phase in ("starting", "warmup", "running", "paused"):
            self.stop("game over")
