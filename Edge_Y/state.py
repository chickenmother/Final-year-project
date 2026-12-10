"""Shared runtime state container, constants, and pure metric helpers for Edge Y."""
from __future__ import annotations

import collections
from dataclasses import dataclass, field
import os
import time
from typing import Any

from common import config as C
from common import pipeline as P
from common.machine import MachineSampler
from common.pipeline import ChannelStats
from common.placement import TaskStats, merge_metrics
from common.resources import ResourceSampler
from common.testplan import (
    PlanError,
    parse_size as _parse_size,
    stream_every as _stream_every,
)
from game.simulation import Game

TICK = 1 / C.TICK_RATE
CLIENT_RENDER_PATTERN = "client_render"
# A run left paused cannot advance its elapsed time, so it can never finish on
# its own; after this long it is finished anyway so an unattended campaign can
# never wedge (observed: a forgotten pause stalled 26 of 30 cells).
PAUSE_LIMIT_S = float(os.environ.get("FYP_PAUSE_LIMIT", "300"))
Y_BUILD = "ws3.5"
SAFE_TESTS = os.environ.get("FYP_TEST_SAFE", "1") != "0"
PIXELS_RAW = os.environ.get("FYP_PIXELS_RAW", "0") == "1"
CHAIN_TIMEOUT = os.environ.get("FYP_CHAIN_TIMEOUT")
REPORT_DIR = os.path.join("logs", "reports")


def default_state():
    """Return a fresh top-level dashboard/status dictionary for Edge Y."""
    return {
        "mode": "X",
        "rtt": 0.0,
        "rtt_zy": 0.0,
        "lag": 0,
        "delay_ms": 0,
        "e2e": 0.0,
        "tick": 0,
        "linked": False,
        "playing": False,
        "paused": False,
        "mode_override": None,
        "test": None,
        "z_stats": {},
        "x_stats": {},
        "x_video": {},
        "x_fps": 0.0,
        "y_fps": 0.0,
        "placement": {},
        "placement_pattern": "legacy",
        "placement_applied": False,
        "next_test": "",
        "x_placement": {},
        "task_stats": {},
        "offload": {},
        "remote_ab": False,
        "edge_only": False,
        "leaderboard": [],
        "reports": [],
        "chain": {},
        "chain_crossings": 0,
        "chain_desc": "",
        "channels": {},
        "x_channels": {},
        "stalls": 0,
        "x_build": "",
        "x_chain": None,
        "chain_warning": "",
        "y_video": {},
    }


def default_y_video():
    """Return the initial Y fallback video configuration dictionary."""
    return {
        "size": tuple(C.Y_SIZE),
        "fps": C.Y_FPS,
        "stream_every": C.Y_STREAM_EVERY,
        "bitrate": C.Y_BITRATE,
        "gop": C.Y_GOP,
        "intra_refresh": False,
    }


@dataclass
class GatewayContext:
    """Mutable runtime state for one Edge Y gateway instance."""

    game: Game = field(default_factory=Game)
    state: dict[str, Any] = field(default_factory=default_state)
    inp: dict[str, Any] = field(
        default_factory=lambda: {"keys": "", "seq": 0, "latch": False}
    )
    zs: dict[Any, dict[str, Any]] = field(default_factory=dict)
    last_fwd: float = 0
    bad: int = 0
    good_since: float | None = None
    paused: bool = False
    up: Any = None
    down: Any = None
    log_f: Any = None
    log_w: Any = None
    y_encoder: Any = None
    last_caps: bool | None = None
    last_stream: bool | None = None
    y_force_key: bool = False
    x_frame_times: collections.deque = field(default_factory=collections.deque)
    y_frame_times: collections.deque = field(default_factory=collections.deque)
    y_frame_sizes: collections.deque = field(default_factory=collections.deque)
    test_runner: Any = None
    task_stats: TaskStats = field(default_factory=TaskStats)
    stream_stats: dict[str, int] = field(
        default_factory=lambda: {"drops": 0, "queue_max": 0, "idr": 0}
    )
    offload: dict[str, Any] = field(
        default_factory=lambda: {"n": 0, "bytes": 0, "kb_s": 0.0, "total": 0}
    )
    offload_window: collections.deque = field(default_factory=collections.deque)
    edge_over_sent: bool = False
    lb_pending: dict[Any, Any] = field(default_factory=dict)
    chain: Any = None
    stream_hold: bool = False
    chain_stats: ChannelStats = field(default_factory=ChannelStats)
    chain_gate: P.FlowGate = field(default_factory=P.FlowGate)
    chain_ticks: collections.deque = field(
        default_factory=lambda: collections.deque(maxlen=120)
    )
    y_video: dict[str, Any] = field(default_factory=default_y_video)
    resources: ResourceSampler = field(default_factory=ResourceSampler)
    machine: MachineSampler = field(default_factory=MachineSampler)


def y_size(ctx: GatewayContext):
    """Render size in force on Y."""
    return tuple(ctx.y_video["size"])


def count_offload(ctx: GatewayContext, nbytes, now=None):
    """Track the state upload rate Y pays for Offload A/B (WS3.2)."""
    if now is None:
        now = time.monotonic()
    ctx.offload_window.append((now, int(nbytes)))
    while ctx.offload_window and ctx.offload_window[0][0] < now - 1.0:
        ctx.offload_window.popleft()
    sent = sum(size for _, size in ctx.offload_window)
    ctx.offload["n"] = len(ctx.offload_window)
    ctx.offload["bytes"] = sent
    ctx.offload["total"] += int(nbytes)
    ctx.offload["kb_s"] = round(sent / 1024, 1)
    ctx.state["offload"] = dict(ctx.offload)


def set_delay(ctx: GatewayContext, ms):
    """Set the injected X<->Y RTT delay (0..400 ms)."""
    ctx.state["delay_ms"] = max(0.0, min(400.0, float(ms)))
    if ctx.up is not None and ctx.down is not None:
        # One-way delay equals half of the configured RTT.
        ctx.up.delay = ctx.down.delay = ctx.state["delay_ms"] / 2000


def window_fps(times, now=None):
    """Return frame count seen in the trailing 1.0 s sliding window."""
    if now is None:
        now = time.monotonic()
    while times and times[0] < now - 1.0:
        times.popleft()
    return float(len(times))


def window_frame_kb(sizes, now=None):
    """Mean size of the pixel frames broadcast in the last second (KB)."""
    if now is None:
        now = time.monotonic()
    while sizes and sizes[0][0] < now - 1.0:
        sizes.popleft()
    if not sizes:
        return 0.0
    return round(sum(n for _, n in sizes) / len(sizes) / 1024, 1)


def chain_tick_rate(ctx: GatewayContext, now=None):
    """Ticks per second over the last two seconds of chain ticks (for the panel)."""
    if len(ctx.chain_ticks) < 2:
        return None
    if now is None:
        now = time.monotonic()
    recent = [item for item in ctx.chain_ticks if item[0] >= now - 2.0]
    if len(recent) < 2:
        return None
    (t0, k0), (t1, k1) = recent[0], recent[-1]
    span = t1 - t0
    return round((k1 - k0) / span, 1) if span > 0 else None


def refresh_task_stats(ctx: GatewayContext, now=None):
    """Merge Y's per-task timings with X's p50s and the measured hops (WS3.1)."""
    ctx.state["task_stats"] = merge_metrics(
        ctx.task_stats.snapshot(),
        ctx.state.get("x_stats"),
        ctx.state.get("rtt"),
        ctx.state.get("rtt_zy"),
    )
    if ctx.chain is not None:
        snap = ctx.chain_stats.snapshot()
        snap["state"] = ctx.chain.tasks
        snap["crossings"] = len(ctx.chain.crossings)
        snap["stream_tier"] = ctx.chain.stream_tier
        ctx.state["channels"] = snap
        ctx.state["stalls"] = snap["stalls"]
        ctx.state["chain_ticks_s"] = chain_tick_rate(ctx, now=now)
        ctx.state["chain_timeouts"] = ctx.chain_gate.timeouts
        ctx.state["chain_inflight"] = ctx.chain_gate.busy


def video_override(environ=None):
    """Campaign-wide video setting from the environment, or ``{}``."""
    env = os.environ if environ is None else environ
    out = {}
    size = env.get("FYP_VIDEO_SIZE", "").strip()
    fps = env.get("FYP_VIDEO_FPS", "").strip()
    if size:
        width, height = _parse_size(size, "FYP_VIDEO_SIZE")
        out["size"] = [width, height]
    if fps:
        try:
            out["fps"] = int(fps)
        except ValueError:
            raise PlanError("FYP_VIDEO_FPS must be an integer") from None
        out["stream_every"] = _stream_every(out["fps"])
    return out


def game_summary(ctx: GatewayContext):
    """Dashboard/panel view of the last executed tick."""
    game = ctx.game
    return {
        "hp": max(0, game.player.hp),
        "max_hp": game.player.max_hp,
        "bots": len(game.bots),
        "obstacles": len(game.obstacles),
        "bullets": len(game.bullets),
        "score": game.score,
        "deaths": game.deaths,
        "tick": game.tick,
        "workload": game.workload.name,
    }
