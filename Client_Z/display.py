"""Display sizing, HUD overlay painting, event pumping, and idle view for End Z."""
from __future__ import annotations

import asyncio
import time
import pygame

from common.display import window_target
from common.win import ensure_visible, window_report
from Client_Z.state import ClientContext, PainterState, record_frame_latency


def apply_display(ctx: ClientContext, stream_size) -> tuple[int, int]:
    """Resize Z's window according to display policy and return target size."""
    display = ctx.display
    info = pygame.display.Info()
    desktop = (info.current_w, info.current_h)
    target = window_target(display["mode"], stream_size, display["fixed"], desktop)
    if target != display["size"]:
        oversized = target[0] >= desktop[0] - 8 or target[1] >= desktop[1] - 80
        flags = pygame.NOFRAME if oversized else 0
        ctx.screen = pygame.display.set_mode(target, flags)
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
        ensure_visible(ctx.screen, centre=True, expect=target)
        display["verify"] = 5
    elif display.get("verify"):
        ensure_visible(ctx.screen, centre=display["verify"] == 5, expect=target)
        display["verify"] -= 1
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
        elapsed = now - st["test_t0"] if st.get("test_t0") else 0.0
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
