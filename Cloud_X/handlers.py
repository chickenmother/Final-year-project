"""WebSocket handler and control/tick message dispatch for Cloud X."""
from __future__ import annotations

import asyncio
import collections
import json
import time

from common import pipeline as P
from common.leaderboard import LeaderboardError
from common.net import ping_reply
from common.pipeline import Chain, ChannelStats
from common.placement import (
    PlacementError,
    TASKS,
    edge_pipeline,
    validate as validate_placement,
)
from game.simulation import Game

from Cloud_X.chain import handle_stage_message
from Cloud_X.state import (
    X_BUILD,
    ServerContext,
    SessionState,
    encoder_name,
    reset_run_resources,
    send_summary,
)
from Cloud_X.video import apply_video, emit_frame, emit_pixels


def build_stats_payload(ctx: ServerContext, session: SessionState) -> dict | None:
    """Build the 1 Hz ``x_stats`` payload for Cloud X (WS5 G / WS6)."""
    out = session.out
    if session.stats_on:
        ctx.machine.sample()
        payload = {"t": "x_stats", **ctx.resources.sample()}
        if ctx.stats.mature():
            payload.update(ctx.stats.snapshot())
        else:
            payload["fps"] = 0.0
        if ctx.chain is not None:
            payload["chain"] = ctx.chain_stats.snapshot()
        payload["machine"] = ctx.machine.summary()
        payload["build"] = X_BUILD
        if ctx.send_wait:
            payload["send_wait_ms"] = send_summary(ctx)
        ctx.out_q_max = max(ctx.out_q_max, len(out["queue"]))
        payload["out_queue"] = {"now": len(out["queue"]), "max": ctx.out_q_max}
        payload["encoder"] = encoder_name(ctx)
        return payload
    if ctx.chain is not None:
        ctx.machine.sample()
        return {
            "t": "x_stats",
            "chain": ctx.chain_stats.snapshot(),
            "machine": ctx.machine.summary(),
            "encoder": encoder_name(ctx),
            **ctx.resources.sample(),
        }
    return None


def handle_placement(ctx: ServerContext, session: SessionState, m: dict) -> dict:
    """Apply preset or custom WS3.1-WS3.5 placement table on Cloud X."""
    out = session.out
    try:
        table = validate_placement(m.get("tasks") or {})
    except PlacementError as exc:
        return {"t": "error", "command": "placement", "message": str(exc)}

    if m.get("custom"):
        ctx.chain = Chain(table)
        ctx.chain_stats = ChannelStats()
        ctx.placement_owner = [task for task in TASKS if table.get(task) == "X"]
        session.remote_ab = session.edge_mode = False
        session.playing = True
        print(f"[{time.strftime('%X')}] X chain: {ctx.chain.describe()}")
        return {
            "t": "placement_ok",
            "custom": True,
            "x": X_BUILD,
            "tasks": {task: "X" for task in ctx.placement_owner},
        }

    ctx.chain = None
    owned = [task for task in TASKS if table.get(task) == "X"]
    missing = [task for task in ("C", "D", "E") if task not in owned]
    ab_on_y = table.get("A") == "Y" and table.get("B") == "Y"
    ab_on_x = "A" in owned and "B" in owned
    edge_only = edge_pipeline(table)
    if not edge_only and (missing or not (ab_on_y or ab_on_x)):
        return {
            "t": "error",
            "command": "placement",
            "message": (
                "X needs C, D, E and either all of A/B or "
                "neither, or the whole A-E pipeline on Y "
                f"(All Edge): {', '.join(missing) or 'A/B split'}"
            ),
        }

    ctx.placement_owner = owned
    session.remote_ab = ab_on_y and not edge_only
    session.edge_mode = edge_only
    if edge_only:
        session.playing = session.paused = session.streaming = False
        out["queue"].clear()
        out["jpeg"] = None
        ctx.stats.reset()
    print(
        f"[{time.strftime('%X')}] X placement: tasks {owned}"
        + (
            " (All Edge: X idle, L only)"
            if edge_only
            else " (A/B from Y state)"
            if session.remote_ab
            else ""
        )
    )
    return {
        "t": "placement_ok",
        "x": X_BUILD,
        "tasks": {task: "X" for task in owned},
    }


def handle_task_leaderboard(ctx: ServerContext, m: dict) -> dict:
    """Process a routed leaderboard (task ``L``) command on Cloud X."""
    ident = m.get("id")
    if ident != "L":
        return {
            "t": "task_result",
            "id": ident,
            "ok": False,
            "error": f"task {ident!r} is not on X",
        }
    op = str(m.get("op") or "")
    try:
        if op == "submit":
            result = ctx.leaderboard.submit(m.get("entry") or {})
        elif op == "top":
            result = {
                "rows": ctx.leaderboard.top(m.get("top", 10)),
                "count": ctx.leaderboard.count(),
            }
        else:
            raise LeaderboardError(f"unknown L op {op!r}")
    except LeaderboardError as exc:
        return {"t": "task_result", "id": "L", "ok": False, "error": str(exc)}
    print(f"[{time.strftime('%X')}] L {op}: {ctx.leaderboard.count()} row(s)")
    return {"t": "task_result", "id": "L", "ok": True, **result}


async def handle_x_message(
    ctx: ServerContext, session: SessionState, send_fn, m: dict
) -> None:
    """Dispatch one decoded JSON control or input/state message from Y."""
    out = session.out
    t = m["t"]
    if t == "reset_resources":
        reset_run_resources(ctx)
        return
    if t == "render":
        try:
            from game.render import set_overdraw

            applied = set_overdraw(m.get("overdraw", 1))
        except Exception as exc:
            applied = 1
            print(f"[{time.strftime('%X')}] overdraw not applied: {exc!r}")
        print(f"[{time.strftime('%X')}] render overdraw x{applied}")
        return
    if t == "stage" and ctx.chain is not None:
        await handle_stage_message(ctx, session, send_fn, m)
        return

    reply = ping_reply(m)
    if reply is not None:
        await send_fn(json.dumps(reply))
    elif t == "snap":
        config = m.get("config")
        if config:
            ctx.game = Game(
                m["s"].get("workload", "light"), seed=ctx.game.seed, config=config
            )
        ctx.game.restore(m["s"])
        ctx.resync, session.playing = False, True
        print(f"resynced at tick {ctx.game.tick}")
    elif t == "caps":
        new = bool(m.get("h264"))
        if new != session.z_h264:
            print(
                f"[{time.strftime('%X')}] X stream codec: "
                f"{'H.264' if new else 'JPEG'}"
            )
            session.z_h264, session.force_key = new, new
    elif t == "need_idr":
        session.force_key = True
    elif t == "stream":
        new = bool(m.get("on", True))
        if new != session.streaming:
            session.streaming = new
            if session.streaming:
                session.force_key = True
            else:
                out["queue"].clear()
                out["jpeg"] = None
            print(
                f"[{time.strftime('%X')}] X video: "
                f"{'streaming' if session.streaming else 'paused (EDGE Y)'}"
            )
    elif t == "pause":
        session.paused = True
        print("game paused")
    elif t == "resume":
        session.paused = False
        print("game resumed")
    elif t == "video":
        reply = await apply_video(ctx, m)
        if reply.get("t") == "video_ok":
            session.force_key = True
            out["queue"].clear()
            out["jpeg"] = None
            ctx.stats.reset()
        await send_fn(json.dumps(reply))
    elif t == "stats":
        session.stats_on = bool(m.get("on", True))
        print(
            f"[{time.strftime('%X')}] X stats: "
            f"{'on' if session.stats_on else 'off'}"
        )
    elif t == "stop":
        session.playing = session.paused = False
        session.streaming = False
        out["queue"].clear()
        out["jpeg"] = None
        ctx.stats.reset()
        await send_fn(json.dumps({"t": "stopped"}))
        print(f"[{time.strftime('%X')}] X stopped by request")
    elif t == "placement":
        await send_fn(json.dumps(handle_placement(ctx, session, m)))
    elif t == "task":
        await send_fn(json.dumps(handle_task_leaderboard(ctx, m)))
    elif t == "start":
        try:
            ctx.game = Game(
                m.get("workload", "light"),
                seed=int(m.get("seed", 12345)),
                config=m.get("config"),
            )
        except Exception as exc:
            print(f"invalid game config ({exc}); using defaults")
            ctx.game = Game(
                m.get("workload", "light"), seed=int(m.get("seed", 12345))
            )
        ctx.resync, ctx.game_over_sent = False, False
        session.paused = False
        session.playing = not session.edge_mode or ctx.chain is not None
        if ctx.chain is not None:
            ctx.chain_stats = ChannelStats()
        session.force_key = True
        out["queue"].clear()
        out["jpeg"] = None
        print(
            f"[{time.strftime('%X')}] game start: "
            f"workload={ctx.game.workload.name} seed={ctx.game.seed} "
            f"hp={ctx.game.player.max_hp} bots={ctx.game.workload.bots} "
            f"obstacles={ctx.game.workload.obstacles}"
        )
    elif t in ("in", "state"):
        if not session.playing:
            return
        if t == "in":
            if session.paused or m["tick"] != ctx.game.tick + 1:
                return
            t_sim = time.perf_counter()
            ctx.game.step_ab(m["keys"])
            sim_ms = (time.perf_counter() - t_sim) * 1000
        else:
            ctx.game.restore(m["s"], effects=False)
            sim_ms = None

        t_hit = time.perf_counter()
        ctx.game.step_c()
        hit_ms = (time.perf_counter() - t_hit) * 1000
        if ctx.game.game_over and not ctx.game_over_sent:
            ctx.game_over_sent, session.playing = True, False
            await send_fn(
                json.dumps(
                    {
                        "t": "game_over",
                        "score": ctx.game.score,
                        "deaths": ctx.game.deaths,
                    }
                )
            )
        if (
            not ctx.game.game_over
            and ctx.game.tick % ctx.x_video["stream_every"] == 0
            and session.streaming
        ):
            await emit_frame(ctx, session, m["seq"], {"sim_ms": sim_ms, "hit_ms": hit_ms})
        if (
            t == "in"
            and m["tick"] > ctx.game.tick + 1
            and (not ctx.resync or time.monotonic() - session.need_at > 2.0)
        ):
            ctx.resync, session.need_at = True, time.monotonic()
            await send_fn(json.dumps({"t": "need_snap"}))


async def handler(ws, ctx: ServerContext) -> None:
    """Serve one Gateway Y WebSocket connection against ``ctx``."""
    ctx.resync = True
    session = SessionState()
    out = session.out
    print(f"Y connected from {ws.remote_address}")
    lock = asyncio.Lock()

    async def send(data):
        t_send = time.perf_counter()
        async with lock:
            t_lock = time.perf_counter()
            await ws.send(data)
        ctx.send_wait.append(
            (
                "frame" if isinstance(data, (bytes, bytearray)) else "json",
                (t_lock - t_send) * 1000,
                (time.perf_counter() - t_lock) * 1000,
            )
        )

    await send(json.dumps({"t": "need_snap"}))

    q, ev = collections.deque(), asyncio.Event()

    async def reader():
        try:
            async for msg in ws:
                q.append(msg)
                ev.set()
        finally:
            ev.set()

    async def sender():
        while True:
            await out["ev"].wait()
            out["ev"].clear()
            while out["queue"]:
                await send(out["queue"].popleft())
            if out["jpeg"] is not None:
                data, out["jpeg"] = out["jpeg"], None
                await send(data)

    async def stats_pump():
        while True:
            await asyncio.sleep(1.0)
            payload = build_stats_payload(ctx, session)
            if payload is not None:
                await send(json.dumps(payload))

    rd = asyncio.create_task(reader())
    sd = asyncio.create_task(sender())
    stp = asyncio.create_task(stats_pump())

    try:
        while True:
            if not q:
                if rd.done():
                    break
                ev.clear()
                await ev.wait()
                continue
            raw = q.popleft()
            if isinstance(raw, (bytes, bytearray)):
                parsed = P.parse_pixels(raw)
                if parsed is not None and ctx.chain is not None:
                    _tick, seq, fmt, size, snapshot, data = parsed
                    ctx.chain_stats.crossing(P.PIXELS, len(raw))
                    await emit_pixels(ctx, session, send, seq, fmt, size, data, snapshot)
                continue
            await handle_x_message(ctx, session, send, json.loads(raw))
    finally:
        rd.cancel()
        sd.cancel()
        stp.cancel()
        await asyncio.gather(rd, sd, stp, return_exceptions=True)
        print("Y disconnected")
