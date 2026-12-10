"""Custom placement stage-chain execution on Edge Y (WS3.5)."""
from __future__ import annotations

import json
import time

from common import pipeline as P
from common.placement import CLIENT_TIER
from Edge_Y.state import CHAIN_TIMEOUT, GatewayContext, game_summary, y_size
from Edge_Y.stream import offload_pixels, stream_frame
from Edge_Y.transport import broadcast, send_state_to_z, send_to_z, submit_score


def on_chain_game_over(ctx: GatewayContext):
    """The custom chain finished the match: broadcast once and stop."""
    ctx.edge_over_sent = True
    ctx.state["playing"] = False
    broadcast(
        ctx,
        json.dumps(
            {"t": "game_over", "score": ctx.game.score, "deaths": ctx.game.deaths}
        ),
        keyframe=True,
    )
    print(f"game over (chain): score={ctx.game.score}")
    submit_score(ctx)
    if ctx.test_runner is not None:
        ctx.test_runner.on_game_over()


def apply_stage(ctx: GatewayContext, name: str, keys: str, seq: int, frame: dict, pixels=None):
    """Run one stage on Y and record its cost (WS3.5)."""
    t0 = time.perf_counter()
    if name == "A":
        ctx.game.step_a(keys)
    elif name == "B":
        ctx.game.step_b()
    elif name == "C":
        ctx.game.step_c()
    elif name == "D":
        frame["surface"] = ctx.game.render_surface(y_size(ctx), smooth=False)
    elif name == "E":
        stream_frame(ctx, seq, frame, pixels)
    ms = (time.perf_counter() - t0) * 1000
    ctx.chain_stats.stage(name, ms)
    if name in ("A", "B"):
        ctx.task_stats.add("sim", ms, "Y")
    elif name == "C":
        ctx.task_stats.add("hit", ms, "Y")
    elif name == "D":
        ctx.task_stats.add("render", ms, "Y")


def forward_chain(ctx: GatewayContext, forward: str, keys: str, seq: int, frame: dict):
    """Ship the tick onward: client state, pixels for D->E, or JSON state."""
    if ctx.chain.owner(forward) == CLIENT_TIER:
        payload = P.client_state_message(
            ctx.game.tick, seq, y_size(ctx), ctx.game.snapshot()
        )
        ctx.chain_stats.crossing(P.STATE, len(payload))
        if not send_state_to_z(ctx, payload):
            ctx.chain_stats.stall(ctx.game.tick)
        ctx.chain_gate.done()
        return
    if forward == "E":
        data, fmt, size = offload_pixels(ctx, frame)
        payload = P.pixels_message(
            ctx.game.tick, seq, fmt, size, ctx.game.snapshot(), data
        )
    else:
        payload = P.stage_message(
            forward, ctx.game.tick, seq, keys, ctx.game.snapshot()
        )
    ctx.chain_stats.crossing(P.PIXELS if forward == "E" else P.STATE, len(payload))
    if ctx.up is None or not ctx.up.put(payload):
        ctx.chain_stats.stall(ctx.game.tick)


def run_chain(ctx: GatewayContext, stage: str, keys="", seq=0, snapshot=None, pixels=None):
    """Run Y's slice of the chain from ``stage``; returns True if it was ours."""
    run, forward = ctx.chain.local_run(stage, "Y")
    if not run:
        return False
    if snapshot is not None:
        ctx.game.restore(snapshot, effects=False)
    frame = {"surface": None}
    for name in run:
        apply_stage(ctx, name, keys, seq, frame, pixels)
        if name == "E":
            pixels = None
    ctx.state["tick"] = ctx.game.tick
    ctx.state["game"] = game_summary(ctx)
    if ctx.game.game_over and not ctx.edge_over_sent:
        on_chain_game_over(ctx)
    if forward is not None:
        forward_chain(ctx, forward, keys, seq, frame)
    else:
        ctx.chain_gate.done()
    return True


def chain_tick(ctx: GatewayContext, keys: str, seq: int):
    """One tick of a custom placement, starting at A's owner."""
    if CHAIN_TIMEOUT:
        ctx.chain_gate.timeout = float(CHAIN_TIMEOUT)
    else:
        ctx.chain_gate.timeout = P.chain_timeout(ctx.state.get("rtt"))
    now = time.monotonic()
    verdict = ctx.chain_gate.begin(ctx.game.tick + 1, now)
    if verdict == P.FlowGate.SKIP:
        return False
    if verdict == P.FlowGate.TIMEOUT:
        print(
            f"[{time.strftime('%X')}] chain: no answer for "
            f"{ctx.chain_gate.timeout:.2f}s; resuming ({ctx.chain_gate.timeouts} "
            f"timeout(s) so far)"
        )
        ctx.chain_gate.begin(ctx.game.tick + 1, time.monotonic())
    ctx.chain_ticks.append((time.monotonic(), ctx.game.tick))
    entry = ctx.chain.first()
    if entry["tier"] == "Y":
        run_chain(ctx, "A", keys, seq)
    else:
        payload = P.stage_message("A", ctx.game.tick + 1, seq, keys)
        ctx.chain_stats.crossing(P.STATE, len(payload))
        if ctx.up is None or not ctx.up.put(payload):
            ctx.chain_stats.stall(ctx.game.tick + 1)
            ctx.chain_gate.done()
    return True
