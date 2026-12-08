"""Custom WS3.5 stage-chain execution for Cloud X."""
from __future__ import annotations

import json
import time

from common import config as C
from common import pipeline as P
from Cloud_X.state import ServerContext, SessionState, x_size
from Cloud_X.video import emit_frame


async def run_chain(ctx: ServerContext, send_fn, stage: str, keys, seq: int, snapshot):
    """Run Cloud X's slice of the custom chain; forward at any tier crossing."""
    run, forward = ctx.chain.local_run(stage, "X")
    if not run:
        return None
    if snapshot is not None:
        ctx.game.restore(snapshot, effects=False)
    stage_ctx = {
        "surface": None,
        "render_ms": None,
        "sim_ms": None,
        "hit_ms": None,
        "stream_here": "E" in run,
        "ended": forward is None,
    }
    for name in run:
        t_stage = time.perf_counter()
        if name == "A":
            t0 = time.perf_counter()
            ctx.game.step_a(keys)
            stage_ctx["sim_ms"] = (time.perf_counter() - t0) * 1000
        elif name == "B":
            t0 = time.perf_counter()
            ctx.game.step_b()
            ms = (time.perf_counter() - t0) * 1000
            stage_ctx["sim_ms"] = (stage_ctx["sim_ms"] or 0.0) + ms
        elif name == "C":
            t0 = time.perf_counter()
            ctx.game.step_c()
            stage_ctx["hit_ms"] = (time.perf_counter() - t0) * 1000
        elif name == "D":
            t0 = time.perf_counter()
            stage_ctx["surface"] = ctx.game.render_surface(x_size(ctx), True)
            stage_ctx["render_ms"] = (time.perf_counter() - t0) * 1000
        ctx.chain_stats.stage(name, (time.perf_counter() - t_stage) * 1000)

    if forward is None:
        return stage_ctx
    if forward == "E":
        fmt = P.pixel_format(raw=False, quality=C.X_QUALITY)
        ctx.chain_stats.set_pixel_format(fmt)
        data = ctx.game.render(x_size(ctx), C.X_QUALITY)
        payload = P.pixels_message(
            ctx.game.tick, seq, fmt, x_size(ctx), ctx.game.snapshot(), data
        )
        ctx.chain_stats.crossing(P.PIXELS, len(payload))
        await send_fn(payload)
        return stage_ctx
    payload = P.stage_message(forward, ctx.game.tick, seq, keys, ctx.game.snapshot())
    ctx.chain_stats.crossing(P.STATE, len(payload))
    await send_fn(payload)
    return stage_ctx


async def handle_stage_message(
    ctx: ServerContext, session: SessionState, send_fn, m: dict
) -> None:
    """Process an incoming WS3.5 ``stage`` control message for Cloud X."""
    if not session.playing:
        return
    try:
        stage, _tick, seq, keys, snapshot = P.parse_stage(m)
    except P.PipelineError as exc:
        print(f"bad stage message: {exc}")
        return
    if session.paused:
        return
    stage_ctx = await run_chain(ctx, send_fn, stage, keys, seq, snapshot)
    if stage_ctx is None:
        return
    if ctx.game.game_over:
        if not ctx.game_over_sent:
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
    elif stage_ctx.get("stream_here"):
        await emit_frame(ctx, session, seq, stage_ctx)
    if stage_ctx.get("ended"):
        await send_fn(P.final_message(ctx.game.tick, seq, ctx.game.snapshot()))
