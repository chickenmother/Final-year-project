"""Shared runtime state container, per-session state, and metric helpers for Cloud X."""
from __future__ import annotations

import asyncio
import collections
from dataclasses import dataclass, field
import time
from typing import Any

from common import config as C
from common.machine import MachineSampler
from common.pipeline import ChannelStats
from common.placement import TASKS
from common.resources import ResourceSampler
from common.xstats import FrameStats
from game.simulation import Game

X_BUILD = "ws3.5"


def default_x_video() -> dict[str, Any]:
    """Return initial Cloud X video encoder/render configuration."""
    return {
        "size": tuple(C.X_SIZE),
        "fps": C.X_FPS,
        "stream_every": C.X_STREAM_EVERY,
        "bitrate": C.X_BITRATE,
        "gop": C.X_GOP,
        "intra_refresh": C.X_INTRA_REFRESH,
    }


@dataclass
class ServerContext:
    """Mutable server-wide state for one Cloud X instance."""

    game: Game = field(default_factory=Game)
    resync: bool = False
    game_over_sent: bool = False
    x_encoder: Any = None
    encode_pool: Any = None
    log_f: Any = None
    log_w: Any = None
    n_logged: int = 0
    stats: FrameStats = field(default_factory=lambda: FrameStats(window_s=2.0))
    x_video: dict[str, Any] = field(default_factory=default_x_video)
    placement_owner: list[str] = field(default_factory=lambda: list(TASKS))
    leaderboard: Any = None
    chain: Any = None
    chain_stats: ChannelStats = field(default_factory=ChannelStats)
    resources: Any = field(default_factory=ResourceSampler)
    machine: Any = field(default_factory=MachineSampler)
    send_wait: collections.deque = field(
        default_factory=lambda: collections.deque(maxlen=2400)
    )
    out_q_max: int = 0


@dataclass
class SessionState:
    """Per-connection mutable state for one Y->X WebSocket session."""

    need_at: float = field(default_factory=time.monotonic)
    z_h264: bool = False
    force_key: bool = True
    streaming: bool = True
    paused: bool = False
    playing: bool = False
    stats_on: bool = False
    remote_ab: bool = False
    edge_mode: bool = False
    out: dict[str, Any] = field(
        default_factory=lambda: {
            "queue": collections.deque(),
            "jpeg": None,
            "ev": asyncio.Event(),
            "need_key": False,
        }
    )


def x_size(ctx: ServerContext) -> tuple[int, int]:
    """Render size in force; single source of truth for encoder, frames, and headers."""
    return tuple(ctx.x_video["size"])


def send_summary(ctx: ServerContext) -> dict[str, dict[str, float]]:
    """``{kind: {n, lock_p50, write_p50, write_max}}`` in ms for frames and JSON."""
    out = {}
    for kind in ("frame", "json"):
        rows = [w for w in ctx.send_wait if w[0] == kind]
        if not rows:
            continue
        locks = sorted(r[1] for r in rows)
        writes = sorted(r[2] for r in rows)
        n = len(rows)
        out[kind] = {
            "n": n,
            "lock_p50": round(locks[n // 2], 1),
            "write_p50": round(writes[n // 2], 1),
            "write_max": round(writes[-1], 1),
        }
    return out


def encoder_name(ctx: ServerContext) -> str | None:
    """Return active video codec name for stats/report attribution."""
    if ctx.x_encoder is not None:
        return ctx.x_encoder.name
    return "jpeg" if C.X_CODEC == "jpeg" else None


def log_frame(
    ctx: ServerContext, tick: int, seq: int, codec: str, key: bool, encode_ms: float, nbytes: int
) -> None:
    """Append one encoded frame row to ``log_x.csv`` and flush every 30 rows."""
    if ctx.log_w is None:
        return
    ctx.log_w.writerow(
        [
            round(time.time(), 3),
            tick,
            seq,
            codec,
            int(bool(key)),
            round(encode_ms, 1),
            nbytes,
        ]
    )
    ctx.n_logged += 1
    if ctx.n_logged % 30 == 0 and ctx.log_f is not None:
        ctx.log_f.flush()


def reset_run_resources(ctx: ServerContext) -> None:
    """Re-base per-run CPU, machine load, send-wait, and queue-depth trackers."""
    ctx.resources.reset()
    ctx.machine.reset()
    ctx.send_wait.clear()
    ctx.out_q_max = 0
