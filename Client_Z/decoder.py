"""Video frame decoding (H.264 / JPEG) and WS5 client_render state presentation for End Z."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import io
import struct
import time
from typing import Any

import pygame

from common import config as C
from common import pipeline as P
from Client_Z.display import apply_display, paint_frame
from Client_Z.state import ClientContext, PainterState

try:
    from common.video import H264Decoder, needs_resync
except ImportError:  # PyAV not installed: JPEG only
    H264Decoder = None

    def needs_resync(_prev_size, _pil):
        return False


@dataclass
class DecoderState:
    """Mutable per-connection codec and frame sequencing state on End Z."""

    decoder: Any = None
    dec_src: str | None = None
    need_key: bool = True
    last_tick: int | None = None
    last_seq: int | None = None
    strides: dict[str, int] = field(default_factory=dict)


def is_tick_jump(last_tick: int | None, tick: int, step: int) -> bool:
    """Return True if ``tick`` moved backwards or skipped past ``last_tick + step``."""
    return last_tick is not None and (
        tick < last_tick or (bool(step) and tick > last_tick + step)
    )


async def decode_h264_frame(
    ctx: ClientContext,
    dec_state: DecoderState,
    src: str,
    msg: bytes | bytearray,
    decoder_cls=None,
):
    """Decode an H.264 packet ``(x/y | key | tick | seq | nal)`` into a pygame surface.

    Returns ``(tick, seq, surface, decode_ms, src_upper)`` or ``None`` if the
    frame was dropped while waiting for a keyframe or produced no output frame.
    """
    cls = H264Decoder if decoder_cls is None else decoder_cls
    if cls is None:
        return None
    keyframe = bool(msg[1])
    tick, s = struct.unpack("!II", msg[2:10])
    payload = msg[10:]
    if dec_state.decoder is None or dec_state.dec_src != src:
        dec_state.decoder = cls(C.Z_DECODER)
        dec_state.dec_src = src
        dec_state.need_key = True
        ctx.st["decoder"] = dec_state.decoder.name
        ctx.st["decoder_changed"] = True
        print(
            f"[{time.strftime('%X')}] H.264 decoder: {dec_state.decoder.name}"
            f"{'' if dec_state.decoder.software else ' (hardware)'}"
        )
        dec_state.last_tick = None

    step = dec_state.strides.get(src)
    if step is None:
        step = C.X_STREAM_EVERY if src == "x" else C.Y_STREAM_EVERY
    if is_tick_jump(dec_state.last_tick, tick, step):
        if not dec_state.need_key:
            ctx.st["want_idr"] = True
        dec_state.need_key = True
    dec_state.last_tick = tick

    if C.X_INTRA_REFRESH and src == "x":
        # Intra-refresh has no periodic IDR; keep decoding to apply rolling updates.
        dec_state.need_key = False
    if dec_state.need_key and not keyframe:
        return None
    if keyframe:
        dec_state.need_key = False
        if not (C.X_INTRA_REFRESH and src == "x"):
            dec_state.decoder.reset()

    t_dec = time.perf_counter()
    frames = await asyncio.to_thread(dec_state.decoder.decode, payload)
    decode_ms = (time.perf_counter() - t_dec) * 1000
    if not frames:
        return None

    pil = frames[-1]
    if needs_resync(ctx.st.get("frame_size"), pil):
        ctx.st["frame_size"] = (pil.width, pil.height)
        dec_state.decoder = cls(C.Z_DECODER)
        dec_state.dec_src = src
        dec_state.need_key = True
        ctx.st["want_idr"] = True
        ctx.st["decoder"] = dec_state.decoder.name
        ctx.st["decoder_changed"] = True
        print(
            "[%s] stream resized to %dx%d: decoder reset, keyframe requested"
            % (time.strftime("%X"), pil.width, pil.height)
        )
    else:
        ctx.st["frame_size"] = (pil.width, pil.height)

    t_copy = time.perf_counter()
    raw = pil.tobytes()
    ctx.st["copy"] = (time.perf_counter() - t_copy) * 1000
    img = pygame.image.frombuffer(raw, pil.size, "RGB")
    return tick, s, img, decode_ms, src.upper()


def decode_jpeg_frame(msg: bytes | bytearray):
    """Decode a JPEG frame ``(X/Y | tick | seq | jpeg_bytes)`` -> ``(tick, seq, img, ms)``."""
    tick, s = struct.unpack("!II", msg[1:9])
    t_dec = time.perf_counter()
    img = pygame.image.load(io.BytesIO(msg[9:]), "f.jpg")
    decode_ms = (time.perf_counter() - t_dec) * 1000
    return tick, s, img, decode_ms


async def present_client_state(
    ctx: ClientContext, dec_state: DecoderState, painter: PainterState, m: dict
) -> None:
    """Restore snapshot sent by Y in client_render mode, render locally, and paint."""
    try:
        tick, s, size, snapshot = P.parse_client_state(m)
    except P.PipelineError as exc:
        print(f"[{time.strftime('%X')}] state: {exc}")
        return
    t0 = time.perf_counter()
    if ctx.z_game is None:
        from game.simulation import Game

        ctx.z_game = Game(
            str(snapshot.get("workload") or "light"), config=ctx.game_config
        )
        print(
            f"[{time.strftime('%X')}] client_render: drawing "
            f"{size[0]}x{size[1]} locally (no encoder)"
        )
    ctx.z_game.restore(snapshot, effects=False)
    target = apply_display(ctx, size)
    surface = ctx.z_game.render_surface(target, smooth=False)
    render_ms = (time.perf_counter() - t0) * 1000
    ctx.st["render"] = render_ms
    first = 1 if s != dec_state.last_seq else 0
    dec_state.last_seq = s
    paint_frame(ctx, painter, surface, s, tick, "state", "Z", render_ms, first)
