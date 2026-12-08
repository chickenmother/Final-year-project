"""Mode failover/recovery, H.264/JPEG fallback encoding, and video rebuilds for Edge Y."""
from __future__ import annotations

import asyncio
import io
import struct
import time

from common import config as C
from common import pipeline as P
from common.testplan import PlanError, stream_every as _stream_every
from Edge_Y.state import GatewayContext, PIXELS_RAW, y_size
from Edge_Y.transport import (
    all_h264,
    broadcast,
    send_stream,
    send_to_z,
    stream_allowed,
)

try:
    from common.video import H264Encoder
except ImportError:  # PyAV not installed: JPEG fallback
    H264Encoder = None


def update_mode(ctx: GatewayContext):
    """Switch between Cloud X and Edge Y based on override, RTT threshold, and hysteresis."""
    override = ctx.state.get("mode_override")
    if override in ("X", "Y"):
        if ctx.state["mode"] != override:
            ctx.state["mode"] = override
            ctx.bad, ctx.good_since = 0, None
            if override == "Y":
                ctx.y_force_key = True
            print(f"[{time.strftime('%X')}] MODE OVERRIDE -> {override}")
            send_stream(ctx)
        return
    r = ctx.state["rtt"]
    if ctx.state["mode"] == "X":
        ctx.bad = ctx.bad + 1 if r > C.HIGH_MS else 0
        if ctx.bad >= C.BAD_COUNT:
            ctx.state["mode"], ctx.bad, ctx.good_since = "Y", 0, None
            ctx.y_force_key = True
            print(f"[{time.strftime('%X')}] SWITCH X -> Y (rtt={r:.0f} ms)")
            send_stream(ctx)
    else:
        if r < C.LOW_MS:
            ctx.good_since = ctx.good_since or time.monotonic()
            if time.monotonic() - ctx.good_since > C.RECOVER_S:
                ctx.state["mode"], ctx.bad = "X", 0
                print(f"[{time.strftime('%X')}] SWITCH Y -> X (rtt={r:.0f} ms)")
                send_stream(ctx)
        else:
            ctx.good_since = None


def offload_pixels(ctx: GatewayContext, frame):
    """Pixels for the D->E crossing: ``(bytes, fmt, size)``."""
    size = y_size(ctx)
    if PIXELS_RAW and frame.get("surface") is not None:
        import pygame

        surface = frame["surface"]
        fmt = P.pixel_format(raw=True)
        ctx.chain_stats.set_pixel_format(fmt)
        return pygame.image.tobytes(surface, "RGBA"), fmt, surface.get_size()
    fmt = P.pixel_format(quality=C.Y_QUALITY)
    ctx.chain_stats.set_pixel_format(fmt)
    return (ctx.game.render(size, C.Y_QUALITY, smooth=False), fmt, size)


def pixels_image(pixels):
    """Decode a D->E pixel payload into a PIL RGB image for the H.264 encoder."""
    from PIL import Image

    fmt, size, data = pixels
    if fmt == "raw":
        return Image.frombytes("RGBA", (int(size[0]), int(size[1])), data).convert(
            "RGB"
        )
    return Image.open(io.BytesIO(data)).convert("RGB")


def _broadcast_h264_packets(ctx: GatewayContext, tick: int, seq: int, packets):
    """Frame and broadcast H.264 NAL packets with Y source marker."""
    for payload, key in packets:
        broadcast(
            ctx,
            b"y" + bytes([1 if key else 0]) + struct.pack("!II", tick, seq) + payload,
            keyframe=key,
        )


def broadcast_y_jpeg(ctx: GatewayContext, tick: int, seq: int, jpeg=None):
    """Broadcast a JPEG frame with Y source marker, rendering if bytes not supplied."""
    if jpeg is None:
        jpeg = ctx.game.render(y_size(ctx), C.Y_QUALITY, smooth=False)
    broadcast(ctx, b"Y" + struct.pack("!II", tick, seq) + jpeg, keyframe=True)


def render_and_stream_fallback(ctx: GatewayContext, seq: int):
    """Render and broadcast one EDGE Y fallback frame during the normal tick loop."""
    if (
        ctx.state["mode"] != "Y"
        or not stream_allowed(ctx)
        or ctx.game.tick % ctx.y_video["stream_every"] != 0
    ):
        return
    tick = ctx.game.tick
    if ctx.y_encoder is not None and all_h264(ctx):
        try:
            if ctx.y_force_key:
                ctx.y_encoder.force_keyframe()
                ctx.y_force_key = False
            t_render = time.perf_counter()
            frame = ctx.game.render_surface(y_size(ctx), smooth=False)
            t_encode = time.perf_counter()
            packets = ctx.y_encoder.encode_surface(frame)
            ctx.task_stats.add("render", (t_encode - t_render) * 1000, "Y")
            ctx.task_stats.add("encode", (time.perf_counter() - t_encode) * 1000, "Y")
            _broadcast_h264_packets(ctx, tick, seq, packets)
            return
        except Exception as exc:
            print(f"H.264 encode failed ({exc!r}); falling back to JPEG")
            ctx.y_encoder = None
    broadcast_y_jpeg(ctx, tick, seq)


def stream_frame(ctx: GatewayContext, seq: int, frame, pixels=None):
    """E stage on Y: encode the tick (H.264 when every Z can decode) and broadcast."""
    every = max(1, int(ctx.y_video.get("stream_every") or 1))
    if not stream_allowed(ctx):
        return
    if every > 1 and ctx.game.tick % every:
        return
    tick = ctx.game.tick
    surface = frame.get("surface")
    if ctx.y_encoder is not None and all_h264(ctx) and (surface is not None or pixels):
        try:
            if ctx.y_force_key:
                ctx.y_encoder.force_keyframe()
                ctx.y_force_key = False
            t_enc = time.perf_counter()
            if surface is not None:
                packets = ctx.y_encoder.encode_surface(surface)
            else:
                packets = ctx.y_encoder.encode(pixels_image(pixels))
            ms = (time.perf_counter() - t_enc) * 1000
            ctx.task_stats.add("encode", ms, "Y")
            ctx.chain_stats.encoded(ms)
            _broadcast_h264_packets(ctx, tick, seq, packets)
            return
        except Exception as exc:
            print(f"H.264 encode failed ({exc!r}); falling back to JPEG")
            ctx.y_encoder = None
    jpeg = pixels[2] if (pixels is not None and len(pixels) == 3 and pixels[0] != "raw") else None
    ctx.chain_stats.encoded()
    broadcast_y_jpeg(ctx, tick, seq, jpeg=jpeg)


async def apply_y_video(ctx: GatewayContext, block, encoder_cls=None):
    """Rebuild Y's encoder for a runtime/plan video setting (WS2.3 extension)."""
    try:
        size = tuple(int(v) for v in (block.get("size") or ctx.y_video["size"]))
        fps = int(block.get("fps") or ctx.y_video["fps"])
        gop = int(block.get("gop") or ctx.y_video["gop"])
        bitrate = int(block.get("bitrate") or ctx.y_video["bitrate"])
        stream_every = _stream_every(fps)
    except (TypeError, ValueError, PlanError) as exc:
        return {"error": f"bad video settings: {exc}"}

    cls = H264Encoder if encoder_cls is None else encoder_cls
    if cls is None:
        return {"error": "PyAV is unavailable; Y is streaming JPEG"}

    def build():
        return cls(size, fps, bitrate, gop, encoder=C.Y_ENCODER)

    try:
        new = await asyncio.to_thread(build)
    except Exception as exc:
        print(f"[{time.strftime('%X')}] Y video: rebuild failed ({exc!r})")
        return {"error": f"Y encoder rebuild failed: {exc}"}

    old, ctx.y_encoder = ctx.y_encoder, new
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    ctx.y_video.update(
        size=(size[0], size[1]),
        fps=fps,
        stream_every=stream_every,
        bitrate=bitrate,
        gop=gop,
    )
    ctx.state["y_video"] = dict(ctx.y_video)
    ctx.y_force_key = True
    for slot in ctx.zs.values():
        slot["queue"].clear()
    send_to_z(
        ctx, P.stride_message("y", 0 if ctx.chain is not None else stream_every)
    )
    print(
        f"[{time.strftime('%X')}] Y video: {new.name} "
        f"{size[0]}x{size[1]} @ {fps} fps (every {stream_every} tick(s)), "
        f"{bitrate} bps, GOP {gop}"
    )
    return dict(ctx.y_video)
