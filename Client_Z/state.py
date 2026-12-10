"""Shared runtime state container, keymap, display policy, and latency helpers for End Z."""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

import pygame

from common import config as C
from common.machine import MachineSampler
from common.resources import ResourceSampler

KEYMAP = (
    ("w", pygame.K_w),
    ("a", pygame.K_a),
    ("s", pygame.K_s),
    ("d", pygame.K_d),
    (" ", pygame.K_SPACE),
)


def default_client_state(test_mode: bool = False) -> dict[str, Any]:
    """Return initial mutable telemetry and test-runner state for End Z."""
    return {
        "e2e": 0.0,
        "e2e_raw": 0.0,
        "rzy": 0.0,
        "want_idr": False,
        "game_over": False,
        "score": 0,
        "deaths": 0,
        "workload": "heavy",
        "pause_requested": False,
        "return_to_menu": False,
        "test_mode": bool(test_mode),
        "test_state": "ready",
        "pattern": "strafe",
        "test_t0": 0.0,
        "fps": 0.0,
        "decode": 0.0,
        "render": 0.0,
        "censored": 0,
    }


def default_display_state(initial_size=(C.WIN_W, C.WIN_H)) -> dict[str, Any]:
    """Return initial window-policy tracking dictionary for End Z."""
    return {
        "mode": C.WIN_MODE,
        "size": tuple(initial_size),
        "fixed": (C.WIN_W, C.WIN_H),
        "verify": 0,
        "needs_repair": False,
        "last_health_check": 0.0,
    }


@dataclass
class PainterState:
    """Mutable HUD overlay and FPS counter state used by frame rendering."""

    overlay: Any = None
    shadow: Any = None
    last_src: str | None = None
    last_codec: str | None = None
    fps_count: int = 0
    fps_t0: float | None = None
    fps_value: float | None = None


@dataclass
class ClientContext:
    """Mutable runtime context for an End Node Z client session."""

    screen: Any = None
    font: Any = None
    game_config: dict[str, Any] = field(default_factory=dict)
    display: dict[str, Any] = field(default_factory=default_display_state)
    sent: dict[int, float] = field(default_factory=dict)
    st: dict[str, Any] = field(default_factory=default_client_state)
    z_game: Any = None
    seq: int = 0
    nframes: int = 0
    running: bool = True
    pending_space: bool = False
    last_frame: Any = None
    stay_on_top: bool = False
    resources: Any = field(default_factory=ResourceSampler)
    machine_sampler: Any = field(default_factory=MachineSampler)
    res_at: list[Any] = field(
        default_factory=lambda: [0.0, {"cpu": 0.0, "rss": None}]
    )
    hwnd: int | None = None
    log_f: Any = None
    log: Any = None
    menu: Any = None
    config_menu: Any = None
    pause_menu: Any = None
    gameover_menu: Any = None
    leaderboard_screen: Any = None


def sample_resources(ctx: ClientContext, now: float | None = None) -> dict[str, Any]:
    """Sample process CPU/RSS and machine load at most 4 times per second."""
    if now is None:
        now = time.monotonic()
    if now - ctx.res_at[0] >= 0.25:
        view = ctx.resources.sample()
        ctx.res_at[0] = now
        ctx.machine_sampler.sample()
        ctx.res_at[1] = {
            "cpu": view.get("cpu_avg") or 0.0,
            "rss": view.get("rss_mb"),
            "machine": ctx.machine_sampler.summary(),
        }
    return ctx.res_at[1]


def is_foreground(ctx: ClientContext) -> bool | None:
    """Return True when Z has keyboard focus, or None if unavailable/headless."""
    try:
        import ctypes

        if ctx.hwnd is None:
            ctx.hwnd = pygame.display.get_wm_info().get("window") or 0
        return bool(ctx.hwnd) and bool(
            ctypes.windll.user32.GetForegroundWindow() == ctx.hwnd
        )
    except Exception:
        return None


def apply_display_policy(display: dict[str, Any], msg: dict[str, Any]) -> None:
    """Apply a Y/panel display policy control payload onto ``display``."""
    mode = str(msg.get("mode") or display["mode"]).lower()
    if mode not in ("auto", "fit", "fixed"):
        mode = "auto"
    if mode == "fixed" and msg.get("size"):
        try:
            display["fixed"] = (int(msg["size"][0]), int(msg["size"][1]))
        except (TypeError, ValueError, IndexError):
            pass
    display["mode"] = mode
    # Force resize recalculation on the next received frame.
    display["size"] = None


def record_frame_latency(
    ctx: ClientContext,
    s: int,
    tick: int,
    codec: str,
    src: str,
    cost_ms: float,
    first: int,
    now: float | None = None,
) -> None:
    """Update e2e EMA/raw latency, write CSV row, or count censored frames."""
    if now is None:
        now = time.monotonic()
    t0 = ctx.sent.get(s)
    if t0:
        ms = (now - t0) * 1000
        if first:
            ctx.st["e2e"] = ms if not ctx.st["e2e"] else 0.9 * ctx.st["e2e"] + 0.1 * ms
            ctx.st["e2e_raw"] = ms
        if ctx.log is not None:
            ctx.log.writerow(
                [
                    round(time.time(), 3),
                    src,
                    codec,
                    tick,
                    first,
                    round(ms, 1),
                    round(cost_ms, 1),
                    round(ctx.st["rzy"], 1),
                ]
            )
    elif first and s >= ctx.st.get("run_seq0", 0):
        # Input aged out of history before this frame landed: mark censored floor.
        ctx.st["censored"] = ctx.st.get("censored", 0) + 1
