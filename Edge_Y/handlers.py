"""WebSocket handlers and simulation/heartbeat loops for Edge Y."""
from __future__ import annotations

import asyncio
import collections
import json
import struct
import time
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from common import config as C
from common import pipeline as P
from common import report as report_mod
from common.pipeline import Chain
from common.placement import (
    CLIENT_TIER,
    client_render as placement_client_render,
    describe as describe_placement,
    edge_pipeline,
    pattern_table,
    remote_ab as placement_remote_ab,
    validate as validate_placement,
)
from common.testplan import PlanError, video_payload
from Edge_Y.chain import apply_stage, chain_tick, run_chain
from Edge_Y.state import (
    REPORT_DIR,
    TICK,
    Y_BUILD,
    GatewayContext,
    count_offload,
    game_summary,
    refresh_task_stats,
    set_delay,
    window_fps,
    window_frame_kb,
)
from Edge_Y.stream import apply_y_video, render_and_stream_fallback, update_mode
from Edge_Y.transport import (
    _lb_timeout,
    broadcast,
    send_caps,
    send_stream,
    send_to_z,
    send_x_control,
    submit_score,
    z_sender,
)
from game.simulation import Game


def _handle_x_json(ctx: GatewayContext, msg: str):
    """Handle one JSON control/telemetry message received from Cloud X."""
    m = json.loads(msg)
    kind = m["t"]
    if kind == "stage" and ctx.chain is not None:
        try:
            stage, _tick, seq, keys, snapshot = P.parse_stage(m)
        except P.PipelineError as exc:
            print(f"bad stage message: {exc}")
            return
        run_chain(ctx, stage, keys, seq, snapshot)
    elif kind == "final":
        if m.get("s") is not None:
            ctx.game.restore(m["s"], effects=False)
            ctx.state["tick"] = ctx.game.tick
            ctx.state["game"] = game_summary(ctx)
            ctx.chain_stats.mirror(len(msg))
        ctx.chain_gate.done()
    elif kind == "pong":
        rtt = (time.monotonic() - m["ts"]) * 1000
        ctx.state["rtt"] = 0.7 * ctx.state["rtt"] + 0.3 * rtt if ctx.state["rtt"] else rtt
        update_mode(ctx)
    elif kind == "need_snap":
        if ctx.up is not None:
            ctx.up.put(
                json.dumps(
                    {"t": "snap", "s": ctx.game.snapshot(), "config": ctx.game.config}
                )
            )
    elif kind == "game_over":
        ctx.state["playing"] = False
        broadcast(ctx, json.dumps(m), keyframe=True)
        print(f"game over: score={m.get('score')}")
        submit_score(ctx)
        if ctx.test_runner is not None:
            ctx.test_runner.on_game_over()
    elif kind == "task_result" and m.get("id") == "L":
        for waiter in list(ctx.lb_pending):
            task = ctx.lb_pending.pop(waiter, None)
            if task is not None:
                task.cancel()
        if m.get("ok"):
            ctx.state["leaderboard"] = m.get("rows") or []
            broadcast(
                ctx,
                json.dumps(
                    {
                        "t": "leaderboard",
                        "rows": ctx.state["leaderboard"],
                        "count": m.get("count", len(ctx.state["leaderboard"])),
                    }
                ),
            )
        else:
            broadcast(
                ctx,
                json.dumps(
                    {
                        "t": "leaderboard",
                        "rows": [],
                        "error": m.get("error") or "L error",
                    }
                ),
            )
            print(f"L error: {m.get('error')}")
    elif kind == "x_stats":
        encoder = {k: v for k, v in m.items() if k not in ("t", "chain")}
        if encoder:
            ctx.state["x_stats"] = encoder
        if m.get("chain") is not None:
            ctx.state["x_channels"] = m["chain"]
    elif kind == "video_ok":
        ctx.state["x_video"] = {k: v for k, v in m.items() if k != "t"}
        if ctx.test_runner is not None:
            ctx.test_runner.on_video_ok(ctx.state["x_video"])
        stride = m.get("stream_every")
        if stride is not None:
            send_to_z(
                ctx, P.stride_message("x", 0 if ctx.chain is not None else int(stride))
            )
        print(
            f"[{time.strftime('%X')}] X video applied: "
            f"{ctx.state['x_video'].get('size')} GOP "
            f"{ctx.state['x_video'].get('gop')}, "
            f"intra-refresh={ctx.state['x_video'].get('intra_refresh')}"
        )
    elif kind == "stopped":
        print(f"[{time.strftime('%X')}] X stopped by request")
    elif kind == "placement_ok":
        ctx.state["x_placement"] = dict(m.get("tasks") or {})
        ctx.state["placement_applied"] = True
        ctx.state["x_build"] = str(m.get("x") or "")
        ctx.state["x_chain"] = bool(m.get("custom"))
        ctx.state["chain_warning"] = P.chain_warning(ctx.chain, m)
        if ctx.state["chain_warning"]:
            print(f"[{time.strftime('%X')}] WARNING: {ctx.state['chain_warning']}")
        print(
            f"[{time.strftime('%X')}] X tasks: {', '.join(ctx.state['x_placement'])}"
            + (f" (build {ctx.state['x_build']})" if ctx.state["x_build"] else "")
        )
    elif kind == "error" and m.get("command") == "placement":
        ctx.state["placement_applied"] = False
        print(f"[{time.strftime('%X')}] placement rejected by X: {m.get('message')}")


async def on_x_msg(ctx: GatewayContext, msg):
    """Handle one Cloud X message arriving after the simulated downlink delay."""
    if isinstance(msg, bytes):
        parsed = P.parse_pixels(msg) if ctx.chain is not None else None
        if parsed is not None:
            _tick, seq, fmt, size, snapshot, data = parsed
            ctx.chain_stats.set_pixel_format(fmt)
            if snapshot is not None:
                ctx.game.restore(snapshot, effects=False)
            ctx.state["tick"] = ctx.game.tick
            ctx.state["game"] = game_summary(ctx)
            apply_stage(ctx, "E", "", seq, {"surface": None}, (fmt, size, data))
            return
        src = msg[0:1]
        if src == b"x":
            tick = struct.unpack("!I", msg[2:6])[0]
            key = bool(msg[1])
        elif src == b"X":
            tick = struct.unpack("!I", msg[1:5])[0]
            key = True
        else:
            return
        if ctx.chain is not None and ctx.chain.owner("D") == CLIENT_TIER:
            return
        ctx.state["lag"] = ctx.game.tick - tick
        ctx.x_frame_times.append(time.monotonic())
        if ctx.state["mode"] == "X" and tick > ctx.last_fwd:
            ctx.last_fwd = tick
            broadcast(ctx, msg, keyframe=key)
    else:
        _handle_x_json(ctx, msg)


async def tick_loop(ctx: GatewayContext):
    """Run Edge Y's 60 Hz simulation, offload, and fallback render loop."""
    nxt = time.monotonic()
    next_res = 0.0
    while True:
        nxt += TICK
        if not ctx.state["playing"] or ctx.paused:
            await asyncio.sleep(TICK)
            nxt = time.monotonic()
            continue
        if time.monotonic() >= next_res:
            next_res = time.monotonic() + 1.0
            view = ctx.resources.sample()
            ctx.state["cpu_y"], ctx.state["rss_y"] = view.get("cpu_avg"), view.get("rss_mb")
        keys = ctx.inp["keys"]
        if ctx.inp["latch"] and " " not in keys:
            keys += " "
        ctx.inp["latch"] = False
        seq = ctx.inp["seq"]
        if ctx.chain is not None:
            chain_tick(ctx, keys, seq)
            now = time.monotonic()
            if nxt < now - 0.2:
                nxt = now
            await asyncio.sleep(max(0, nxt - now))
            continue
        t_sim = time.perf_counter()
        ctx.game.step_ab(keys)
        ctx.task_stats.add("sim", (time.perf_counter() - t_sim) * 1000, "Y")
        if ctx.state.get("remote_ab"):
            payload = json.dumps(
                {
                    "t": "state",
                    "tick": ctx.game.tick,
                    "seq": seq,
                    "keys": keys,
                    "s": ctx.game.snapshot(),
                }
            )
            count_offload(ctx, len(payload))
            ctx.up.put(payload)
        t_hit = time.perf_counter()
        ctx.game.step_c()
        ctx.task_stats.add("hit", (time.perf_counter() - t_hit) * 1000, "Y")
        ctx.state["tick"] = ctx.game.tick
        ctx.state["game"] = game_summary(ctx)
        if ctx.state.get("edge_only"):
            if ctx.game.game_over and not ctx.edge_over_sent:
                ctx.edge_over_sent = True
                ctx.state["playing"] = False
                broadcast(
                    ctx,
                    json.dumps(
                        {
                            "t": "game_over",
                            "score": ctx.game.score,
                            "deaths": ctx.game.deaths,
                        }
                    ),
                    keyframe=True,
                )
                print(f"game over (edge): score={ctx.game.score}")
                submit_score(ctx)
                if ctx.test_runner is not None:
                    ctx.test_runner.on_game_over()
        else:
            ctx.up.put(
                json.dumps(
                    {"t": "in", "tick": ctx.game.tick, "keys": keys, "seq": seq}
                )
            )
        render_and_stream_fallback(ctx, seq)
        now = time.monotonic()
        if nxt < now - 0.2:
            nxt = now
        await asyncio.sleep(max(0, nxt - now))


async def ping_loop(ctx: GatewayContext):
    """Periodic 5 Hz RTT probe, FPS windowing, runner tick, and CSV log loop."""
    while True:
        now = time.monotonic()
        if ctx.up is not None and ctx.up.fn is not None:
            ctx.up.put(json.dumps({"t": "ping", "ts": now}))
        ctx.state["x_fps"] = window_fps(ctx.x_frame_times, now)
        ctx.state["y_fps"] = window_fps(ctx.y_frame_times, now)
        ctx.state["y_frame_kb"] = window_frame_kb(ctx.y_frame_sizes, now)
        refresh_task_stats(ctx, now=now)
        if ctx.test_runner is not None:
            try:
                ctx.test_runner.tick(now)
            except Exception as exc:
                print(f"[{time.strftime('%X')}] test_runner.tick error: {exc!r}")
        if ctx.log_w is not None and ctx.log_f is not None:
            ctx.log_w.writerow(
                [
                    round(time.time(), 3),
                    ctx.state["mode"],
                    round(ctx.state["rtt"], 1),
                    ctx.state["delay_ms"],
                    round(ctx.state["e2e"], 1),
                    round(ctx.state["rtt_zy"], 1),
                    int(ctx.state["linked"]),
                ]
            )
            ctx.log_f.flush()
        await asyncio.sleep(0.2)


async def _handle_z_json(ctx: GatewayContext, ws, slot: dict, lock, m: dict):
    """Handle one JSON message arriving from an End Z websocket."""
    kind = m.get("t")
    if kind == "hello":
        slot["h264"] = bool(m.get("h264"))
        print(f"Z codec support: h264={slot['h264']}")
        send_caps(ctx)
        return
    if kind == "pause":
        ctx.paused = True
        ctx.state["paused"] = True
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "pause"}))
        print("game paused")
        return
    if kind == "resume":
        ctx.paused = False
        ctx.state["paused"] = False
        if ctx.up is not None:
            ctx.up.put(json.dumps({"t": "resume"}))
        print("game resumed")
        return
    if kind == "start":
        workload = m.get("workload", "light")
        seed = int(m.get("seed", 12345))
        config = m.get("config")
        try:
            ctx.game = Game(workload, seed=seed, config=config)
        except Exception as exc:
            print(f"invalid game config ({exc}); using defaults")
            ctx.game = Game(workload, seed=seed)
        ctx.paused = False
        ctx.state["paused"] = False
        if ctx.y_encoder is not None:
            ctx.y_encoder.force_keyframe()
        for peer_slot in ctx.zs.values():
            peer_slot["queue"].clear()
        ctx.state.update(tick=0, mode="X", e2e=0.0, rtt_zy=0.0, lag=0, playing=True)
        ctx.inp.update(keys="", seq=0, latch=False)
        ctx.last_fwd, ctx.bad, ctx.good_since = 0, 0, None
        ctx.y_force_key = False
        ctx.edge_over_sent = False
        send_stream(ctx)
        if ctx.state.get("edge_only"):
            print(
                f"[{time.strftime('%X')}] game start (edge only): X is idle, Y renders"
            )
        elif ctx.up is not None:
            ctx.up.put(
                json.dumps(
                    {
                        "t": "start",
                        "workload": workload,
                        "seed": seed,
                        "config": ctx.game.config,
                    }
                )
            )
        print(
            f"[{time.strftime('%X')}] game start requested: "
            f"workload={workload} seed={seed} "
            f"hp={ctx.game.player.max_hp} bots={ctx.game.workload.bots} "
            f"obstacles={ctx.game.workload.obstacles}"
        )
        if ctx.test_runner is not None:
            ctx.test_runner.on_game_start()
        return
    if kind == "version":
        await ws.send(
            json.dumps(
                {
                    "t": "version",
                    "y": Y_BUILD,
                    "leaderboard": True,
                    "placement": True,
                    "x_video": True,
                }
            )
        )
        return
    if kind == "leaderboard_get":
        top = m.get("top", 10)
        if not send_x_control(ctx, {"t": "task", "id": "L", "op": "top", "top": top}):
            await ws.send(
                json.dumps(
                    {
                        "t": "leaderboard",
                        "rows": [],
                        "error": "Cloud X is not linked",
                    }
                )
            )
            return
        task = ctx.lb_pending.pop(ws, None)
        if task is not None:
            task.cancel()
        ctx.lb_pending[ws] = asyncio.create_task(_lb_timeout(ctx, ws))
        return
    if "keys" not in m:
        return
    ctx.inp["keys"], ctx.inp["seq"] = m["keys"], m["n"]
    ctx.state["e2e"] = m.get("e2e", 0.0)
    if m.get("display"):
        ctx.state["z_display"] = m["display"]
    ctx.state["e2e_raw"] = m.get("e2e_raw", ctx.state["e2e"])
    ctx.state["rtt_zy"] = m.get("rzy", ctx.state["rtt_zy"])
    if m.get("decoder"):
        ctx.state["z_decoder"] = m["decoder"]
    if "censored" in m:
        ctx.state["z_censored"] = m["censored"]
    if m.get("cpus"):
        ctx.state["z_cpus"] = m["cpus"]
    if "focus" in m:
        ctx.state["z_focus"] = bool(m["focus"])
    if m.get("build"):
        ctx.state["z_build"] = m["build"]
    if "fps" in m or "decode" in m or "render" in m:
        ctx.state["z_stats"] = {
            "fps": float(m.get("fps", 0.0)),
            "decode": float(m.get("decode", 0.0)),
            "render": float(m.get("render", 0.0)),
            "present": m.get("present"),
            "copy": m.get("copy"),
            "cpu": m.get("cpu"),
            "rss": m.get("rss"),
            "machine": (
                m.get("machine")
                or (ctx.state.get("z_stats") or {}).get("machine")
            ),
        }
    if m.get("want_idr"):
        if ctx.state["mode"] == "Y" and ctx.y_encoder is not None:
            ctx.y_force_key = True
        elif ctx.up is not None:
            ctx.up.put(json.dumps({"t": "need_idr"}))
    if "pts" in m:
        async with lock:
            await ws.send(json.dumps({"t": "pong", "ts": m["pts"]}))
    if " " in m["keys"]:
        ctx.inp["latch"] = True


async def z_handler(ctx: GatewayContext, ws):
    """WebSocket session handler for one End Z client."""
    slot = {
        "queue": collections.deque(),
        "ev": asyncio.Event(),
        "h264": False,
        "ctl": collections.deque(),
    }
    lock = asyncio.Lock()
    ctx.zs[ws] = slot
    sender = asyncio.create_task(z_sender(ws, slot, lock))
    ctx.state["z_connected"] = True
    print("Z connected")
    send_caps(ctx)
    try:
        async for msg in ws:
            await _handle_z_json(ctx, ws, slot, lock, json.loads(msg))
    finally:
        sender.cancel()
        ctx.zs.pop(ws, None)
        ctx.state["z_connected"] = bool(ctx.zs)
        waiter = ctx.lb_pending.pop(ws, None)
        if waiter is not None:
            waiter.cancel()
        if not ctx.zs:
            ctx.inp["keys"] = ""
            ctx.state["playing"] = False
        send_caps(ctx)


async def _dispatch_dash_command(ctx: GatewayContext, ws, cmd: str | None, m: dict, report_dir=None):
    """Execute one dashboard/panel command over the control websocket."""
    if report_dir is not None:
        rdir = report_dir
    elif ctx.test_runner is not None:
        rdir = ctx.test_runner.directory
    else:
        rdir = REPORT_DIR
    if cmd == "test_start":
        if ctx.test_runner is None:
            raise RuntimeError("test runner is not ready")
        await ctx.test_runner.start(m.get("plan") or {})
    elif cmd == "test_pause":
        if ctx.test_runner is not None:
            ctx.test_runner.pause("panel")
    elif cmd == "test_resume":
        if ctx.test_runner is not None:
            ctx.test_runner.resume()
    elif cmd == "test_stop":
        if ctx.test_runner is not None:
            ctx.test_runner.stop("panel")
    elif cmd == "set_plan":
        if ctx.test_runner is None:
            raise RuntimeError("test runner is not ready")
        ctx.test_runner.set_plan(m.get("plan") or {})
    elif cmd == "set_next_test":
        ctx.state["next_test"] = str(m.get("label") or "").strip()[:80]
    elif cmd == "list_reports":
        await ws.send(
            json.dumps({"t": "reports", "reports": ctx.state.get("reports", [])})
        )
    elif cmd == "get_report":
        report = report_mod.load(rdir, m.get("id"))
        await ws.send(json.dumps({"t": "report", "report": report}))
    elif cmd == "placement":
        raw = m.get("tasks")
        if raw is not None:
            table = validate_placement(raw, require_all=True)
            ctx.state["placement_pattern"] = "custom"
        else:
            name = str(m.get("pattern") or "").strip().lower()
            table = pattern_table(name)
            ctx.state["placement_pattern"] = name
        ctx.state["placement"] = table or {}
        ctx.state["placement_applied"] = False
        ctx.state["edge_only"] = edge_pipeline(table)
        ctx.state["remote_ab"] = (
            placement_remote_ab(table) and not ctx.state["edge_only"]
        )
        if table is not None and (
            placement_client_render(table)
            or ctx.state["placement_pattern"] == "custom"
        ):
            ctx.chain = Chain(table)
            ctx.state["chain"] = ctx.chain.pattern
            ctx.state["chain_crossings"] = len(ctx.chain.crossings)
            ctx.state["chain_desc"] = ctx.chain.describe()
            ctx.chain_gate.reset()
            print(f"[{time.strftime('%X')}] placement: chain {ctx.chain.describe()}")
        elif ctx.chain is not None:
            ctx.chain = None
            ctx.state["chain"] = {}
            ctx.state["chain_crossings"] = 0
            ctx.state["chain_desc"] = ""
        if table is None:
            print(f"[{time.strftime('%X')}] placement: legacy whole-pipeline")
        elif not send_x_control(ctx, {"t": "placement", "tasks": dict(table)}):
            raise RuntimeError("Cloud X is not linked")
        else:
            print(
                f"[{time.strftime('%X')}] placement: {describe_placement(table)}"
            )
    elif cmd == "x_video":
        payload = video_payload(m.get("preset"))
        if payload is None:
            raise ValueError(
                f"no runtime video preset {m.get('preset')!r}; use A0/A1/A2/intra"
            )
        if not send_x_control(ctx, payload):
            raise RuntimeError("Cloud X is not linked")
    elif cmd == "display":
        mode = str(m.get("mode") or "auto").lower()
        if mode not in ("auto", "fit", "fixed"):
            raise ValueError(f"unknown display mode {mode!r}")
        payload = {"t": "display", "mode": mode}
        if m.get("size"):
            payload["size"] = list(m["size"])
        if not send_to_z(ctx, json.dumps(payload)):
            raise RuntimeError("no End Z is connected")
    elif cmd == "video":
        target = str(m.get("target") or "x").strip().lower()
        block = {
            key: m[key]
            for key in ("size", "fps", "bitrate", "gop", "intra_refresh")
            if key in m
        }
        if target == "y":
            applied = await apply_y_video(ctx, block)
            if applied.get("error"):
                raise RuntimeError(applied["error"])
            await ws.send(json.dumps({"t": "video_ok", "target": "y", **applied}))
        elif target == "x":
            if not send_x_control(ctx, {"t": "video", **block}):
                raise RuntimeError("Cloud X is not linked")
        else:
            raise ValueError(f"unknown video target {target!r}")
    elif cmd == "x_stats":
        if not send_x_control(ctx, {"t": "stats", "on": bool(m.get("on", True))}):
            raise RuntimeError("Cloud X is not linked")
    elif cmd == "x_stop":
        if not send_x_control(ctx, {"t": "stop"}):
            raise RuntimeError("Cloud X is not linked")
    elif cmd == "delay_ms":
        set_delay(ctx, m.get("delay_ms", 0))
    else:
        raise ValueError(f"unknown command {cmd!r}")


async def dash_handler(ctx: GatewayContext, ws):
    """WebSocket session handler for dashboard and panel clients."""
    panel = False
    ctx.state["panels"] = int(ctx.state.get("panels") or 0) + 1

    async def tx():
        while True:
            await ws.send(json.dumps(ctx.state))
            await asyncio.sleep(0.2)

    t = asyncio.create_task(tx())
    try:
        async for raw in ws:
            try:
                m = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if not isinstance(m, dict):
                continue
            if m.get("cmd") == "hello":
                panel = True
                await ws.send(
                    json.dumps(
                        {"t": "hello", "reports": ctx.state.get("reports", [])}
                    )
                )
                continue
            if "delay_ms" in m and "cmd" not in m:
                set_delay(ctx, m["delay_ms"])
                continue
            cmd = m.get("cmd")
            try:
                await _dispatch_dash_command(ctx, ws, cmd, m)
            except (PlanError, ValueError, OSError, RuntimeError) as exc:
                await ws.send(
                    json.dumps({"t": "error", "command": cmd, "message": str(exc)})
                )
                if not panel:
                    print(f"dashboard command failed ({cmd}): {exc}")
    finally:
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        ctx.state["panels"] = max(0, int(ctx.state.get("panels") or 1) - 1)


async def x_session(ctx: GatewayContext):
    """One connection to Cloud X. Returns when the link closes."""
    async with connect(
        C.X_URI,
        max_size=4 << 20,
        compression=None,
        ping_interval=C.PING_INTERVAL,
        ping_timeout=C.PING_TIMEOUT,
    ) as xws:
        print(f"connected to X at {C.X_URI}")
        ctx.last_fwd, ctx.bad, ctx.good_since = 0, 0, None
        ctx.last_caps, ctx.last_stream = None, None
        ctx.state["linked"], ctx.state["rtt"] = True, 0.0

        async def _down_sink(msg):
            await on_x_msg(ctx, msg)

        ctx.up.fn, ctx.down.fn = xws.send, _down_sink
        ctx.up.delay = ctx.down.delay = ctx.state["delay_ms"] / 2000
        send_caps(ctx)
        send_stream(ctx)

        async def rx():
            async for m in xws:
                ctx.down.put(m)

        task = asyncio.create_task(rx())
        try:
            await task
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            ctx.state["linked"], ctx.state["rtt"] = False, 0.0
            ctx.up.fn = ctx.down.fn = None
            ctx.up.clear()
            ctx.down.clear()
