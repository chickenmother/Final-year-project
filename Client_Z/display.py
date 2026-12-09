"""Display sizing, HUD overlay painting, event pumping, and idle view for End Z."""
from __future__ import annotations

import asyncio
import time
import pygame

from common.display import window_target
from common.win import (
    desktop_size,
    ensure_visible,
    keep_on_top,
    window_needs_repair,
    window_report,
)
from Client_Z.state import ClientContext, PainterState, record_frame_latency

_REPAIR_EVENTS = tuple(
    ev
    for ev in (
        getattr(pygame, name, None)
        for name in (
            "WINDOWEXPOSED",
            "WINDOWRESTORED",
            "WINDOWSHOWN",
            "WINDOWSIZECHANGED",
            "VIDEOEXPOSE",
        )
    )
    if ev is not None
)


def paint_ready_screen(
    ctx: ClientContext, subtitle: str = "Waiting for Middle Y / test..."
) -> None:
    """Paint an initial idle frame so DWM / TeamViewer see an active client surface."""
    screen = ctx.screen
    if screen is None:
        return
    try:
        screen.fill((15, 23, 42))
        if ctx.font is not None:
            title = ctx.font.render("Z - end node ready", True, (56, 189, 248))
            sub = ctx.font.render(subtitle, True, (226, 232, 240))
            sw, sh = screen.get_size()
            screen.blit(title, ((sw - title.get_width()) // 2, sh // 2 - 28))
            screen.blit(sub, ((sw - sub.get_width()) // 2, sh // 2 + 8))
        pygame.display.flip()
    except Exception:
        pass


def apply_display(
    ctx: ClientContext, stream_size, now: float | None = None
) -> tuple[int, int]:
    """Resize Z's window according to display policy and recover collapsed surfaces."""
    display = ctx.display
    info = pygame.display.Info()
    desktop = desktop_size() or (info.current_w, info.current_h)
    target = window_target(display["mode"], stream_size, display["fixed"], desktop)
    oversized = target[0] >= desktop[0] - 8 or target[1] >= desktop[1] - 80
    flags = pygame.NOFRAME if oversized else 0
    if target != display["size"]:
        ctx.screen = pygame.display.set_mode(target, flags)
        if ctx.stay_on_top:
            keep_on_top(True)
        display["size"] = target
        pygame.display.set_caption(
            f"Z - end node ({target[0]}x{target[1]}, {display['mode']}"
            f"{', borderless' if oversized else ''})"
        )
        print(
            f"[{time.strftime('%X')}] display: {target[0]}x{target[1]} "
            f"({display['mode']}, stream "
            f"{int(stream_size[0])}x{int(stream_size[1])}"
            f"{', borderless' if oversized else ''})"
        )
        ensure_visible(
            ctx.screen, centre=True, insist=bool(ctx.stay_on_top), expect=target
        )
        display["verify"] = 5
        display["needs_repair"] = False
        return target

    if now is None:
        now = time.monotonic()
    last_check = float(display.get("last_health_check") or 0.0)
    periodic = (now - last_check) >= 2.0
    needs_repair = bool(display.get("needs_repair"))
    verify_left = int(display.get("verify") or 0)
    if needs_repair or verify_left or periodic:
        display["last_health_check"] = now
        surface_mismatch = ctx.screen is None or ctx.screen.get_size() != target
        broken = needs_repair or surface_mismatch or window_needs_repair(expect=target)
        if broken:
            ensure_visible(
                ctx.screen, centre=True, insist=bool(ctx.stay_on_top), expect=target
            )
            if surface_mismatch or window_needs_repair(expect=target):
                ctx.screen = pygame.display.set_mode(target, flags)
                if ctx.stay_on_top:
                    keep_on_top(True)
                ensure_visible(
                    ctx.screen, centre=True, insist=bool(ctx.stay_on_top), expect=target
                )
            print(f"[{time.strftime('%X')}] [display] recovered window -> {window_report()}")
            display["needs_repair"] = False
        elif verify_left:
            ensure_visible(ctx.screen, centre=verify_left == 5, expect=target)
        if verify_left:
            display["verify"] = verify_left - 1
    return target


def format_overlay_text(
    st: dict, src: str, codec: str, cost_ms: float, now: float | None = None
) -> str:
    """Format the top-left HUD string for the active source and codec."""
    if codec == "state":
        txt = (
            f"CLIENT RENDER (state)   input->display "
            f"{st['e2e']:.0f} ms   Y link {st['rzy']:.0f} ms"
            f"   render {cost_ms:.1f} ms"
        )
    else:
        txt = (
            f"{'CLOUD X' if src == 'X' else 'EDGE Y'} "
            f"({'H.264' if codec == 'h264' else 'JPEG'})"
            f"   input->display {st['e2e']:.0f} ms   "
            f"Y link {st['rzy']:.0f} ms"
        )
    if st.get("test_mode"):
        if now is None:
            now = time.monotonic()
        elapsed = now - st["test_t0"] if st["test_t0"] else 0.0
        txt = f"TEST {st['test_state'].upper():<8} {elapsed:5.1f}s   " + txt
    return txt


def paint_frame(
    ctx: ClientContext,
    painter: PainterState,
    img,
    s: int,
    tick: int,
    codec: str,
    src: str,
    cost_ms: float,
    first: int,
) -> None:
    """Blit one frame, record latency, refresh HUD/FPS overlay, and flip."""
    col = (80, 255, 120) if src == "X" else (255, 170, 50)
    t_present = time.perf_counter()
    ctx.last_frame = img
    ctx.screen.blit(img, (0, 0))
    now = time.monotonic()
    record_frame_latency(ctx, s, tick, codec, src, cost_ms, first, now=now)
    ctx.nframes += 1
    painter.fps_count += 1
    if painter.fps_t0 is None:
        painter.fps_t0 = now
    elif now - painter.fps_t0 >= 1.0:
        painter.fps_value = painter.fps_count / (now - painter.fps_t0)
        painter.fps_count, painter.fps_t0 = 0, now
        ctx.st["fps"] = painter.fps_value
    if ctx.nframes % 30 == 0 and ctx.log_f is not None:
        ctx.log_f.flush()
    if (
        painter.overlay is None
        or src != painter.last_src
        or codec != painter.last_codec
        or ctx.nframes % 12 == 0
    ):
        txt = format_overlay_text(ctx.st, src, codec, cost_ms, now=now)
        painter.shadow = ctx.font.render(txt, True, (0, 0, 0))
        painter.overlay = ctx.font.render(txt, True, col)
        painter.last_src, painter.last_codec = src, codec
    ctx.screen.blit(painter.shadow, (11, 11))
    ctx.screen.blit(painter.overlay, (10, 10))
    fps_label = "-- FPS" if painter.fps_value is None else f"{painter.fps_value:.0f} FPS"
    fps_text = ctx.font.render(fps_label, True, col)
    fps_shadow = ctx.font.render(fps_label, True, (0, 0, 0))
    fps_x = ctx.screen.get_width() - fps_text.get_width() - 11
    ctx.screen.blit(fps_shadow, (fps_x + 1, 11))
    ctx.screen.blit(fps_text, (fps_x, 10))
    pygame.display.flip()
    ctx.st["present"] = (time.perf_counter() - t_present) * 1000


def pump_events(ctx: ClientContext) -> bool:
    """Process pending pygame events; return False once the window closes."""
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            ctx.running = False
        elif event.type in _REPAIR_EVENTS:
            ctx.display["needs_repair"] = True
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if not ctx.st["test_mode"]:
                ctx.st["pause_requested"] = True
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
            if not ctx.st["test_mode"]:
                ctx.pending_space = True
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
            ensure_visible(
                ctx.screen,
                centre=True,
                insist=True,
                expect=(ctx.display.get("size") or ctx.screen.get_size()),
            )
            print(f"[{time.strftime('%X')}] {window_report()}")
    return ctx.running


async def idle_loop(ctx: ClientContext, text: str) -> None:
    """Keep the window alive with a status banner while Y is unreachable."""
    while ctx.running:
        pump_events(ctx)
        if ctx.last_frame is not None:
            ctx.screen.blit(ctx.last_frame, (0, 0))
        ctx.screen.blit(ctx.font.render(text, True, (255, 80, 80)), (10, 10))
        pygame.display.flip()
        await asyncio.sleep(0.1)
