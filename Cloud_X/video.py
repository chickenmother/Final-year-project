"""Video encoder rebuild and frame/pixel packet emission for Cloud X."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import struct
import time

from common import config as C
from common import pipeline as P
from common.testplan import PlanError, stream_every as _stream_every
from Cloud_X.state import ServerContext, SessionState, log_frame, x_size

try:
    from common.video import H264Encoder
except ImportError:  # PyAV not installed: JPEG only
    H264Encoder = None


def _safe_close(encoder) -> None:
    try:
        encoder.close()
    except Exception:
        pass


def _get_encode_pool(ctx: ServerContext) -> ThreadPoolExecutor:
    pool = getattr(ctx, "encode_pool", None)
    if pool is None:
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="x_encode")
        ctx.encode_pool = pool
    return pool


def close_encode_pool(ctx: ServerContext) -> None:
    """Shut down Cloud X's single-worker async encode pool if active."""
    pool = getattr(ctx, "encode_pool", None)
    if pool is not None:
        ctx.encode_pool = None
        pool.shutdown(wait=True)


async def apply_video(ctx: ServerContext, m: dict, encoder_cls=None) -> dict:
    """Rebuild Cloud X's H.264 encoder for a runtime ``video`` command (WS2.3)."""
    cls = H264Encoder if encoder_cls is None else encoder_cls
    if cls is None:
        return {
            "t": "error",
            "command": "video",
            "message": "PyAV is unavailable; X is streaming JPEG",
        }
    try:
        size = tuple(int(v) for v in (m.get("size") or ctx.x_video["size"]))
        fps = int(m.get("fps") or ctx.x_video["fps"])
        gop = int(m.get("gop") or ctx.x_video["gop"])
        bitrate = int(m.get("bitrate") or ctx.x_video["bitrate"])
        intra = bool(m.get("intra_refresh", ctx.x_video["intra_refresh"]))
        encoder = str(m.get("encoder") or C.X_ENCODER)
        stream_every = _stream_every(fps)
    except (TypeError, ValueError, PlanError) as exc:
        return {"t": "error", "command": "video", "message": f"bad settings: {exc}"}

    def build():
        return cls(size, fps, bitrate, gop, encoder=encoder, intra_refresh=intra)

    try:
        new = await asyncio.to_thread(build)
    except Exception as exc:
        print(f"[{time.strftime('%X')}] video: encoder rebuild failed ({exc!r})")
        return {
            "t": "error",
            "command": "video",
            "message": f"encoder rebuild failed: {exc}",
        }

    old, ctx.x_encoder = ctx.x_encoder, new
    if old is not None:
        if getattr(ctx, "encode_pool", None) is not None:
            ctx.encode_pool.submit(_safe_close, old)
        else:
            _safe_close(old)
    ctx.x_video.update(
        size=(size[0], size[1]),
        fps=fps,
        stream_every=stream_every,
        bitrate=bitrate,
        gop=gop,
        intra_refresh=intra,
    )
    print(
        f"[{time.strftime('%X')}] X video: {new.name} "
        f"{size[0]}x{size[1]} @ {fps} fps (every {stream_every} tick(s)), "
        f"{bitrate} bps, GOP {gop}, "
        f"intra-refresh={'on' if intra else 'off'}"
    )
    return {
        "t": "video_ok",
        "encoder": new.name,
        "gop": gop,
        "size": [size[0], size[1]],
        "fps": fps,
        "stream_every": stream_every,
        "bitrate": bitrate,
        "intra_refresh": intra,
    }


async def emit_frame(
    ctx: ServerContext, session: SessionState, seq: int, stage_ctx=None
) -> int | None:
    """Render and encode one tick for End Z (WS3.2 path and WS3.5 stages D/E)."""
    stage_ctx = stage_ctx or {}
    every = max(1, int(ctx.x_video.get("stream_every") or 1))
    if every > 1 and ctx.game.tick % every:
        return None
    t0 = time.perf_counter()
    is_key = True
    render_ms = stage_ctx.get("render_ms")
    out = session.out
    size = x_size(ctx)
    enc = ctx.x_encoder
    if enc is not None and session.z_h264:
        try:
            frame = stage_ctx.get("surface")
            if frame is None:
                t_render = time.perf_counter()
                frame = ctx.game.render_surface(size, True)
                render_ms = (time.perf_counter() - t_render) * 1000
            if session.force_key or out["need_key"]:
                enc.force_keyframe()
                session.force_key = out["need_key"] = False
            if C.ASYNC_ENCODE:
                loop = asyncio.get_running_loop()
                packets = await loop.run_in_executor(
                    _get_encode_pool(ctx), enc.encode_surface, frame
                )
            else:
                packets = enc.encode_surface(frame)
            nbytes, codec, is_key = 0, "h264", False
            for payload, key in packets:
                nbytes += len(payload)
                is_key = is_key or key
                out["queue"].append(
                    b"x"
                    + bytes([1 if key else 0])
                    + struct.pack("!II", ctx.game.tick, seq)
                    + payload
                )
            if out["queue"]:
                out["ev"].set()
            if len(out["queue"]) > 90:
                out["queue"].clear()
                out["need_key"] = True
        except Exception as exc:
            print(f"H.264 encode failed ({exc!r}); falling back to JPEG")
            ctx.x_encoder = None
            jpg = ctx.game.render(size, C.X_QUALITY)
            out["jpeg"] = b"X" + struct.pack("!II", ctx.game.tick, seq) + jpg
            out["ev"].set()
            nbytes, codec, is_key = len(jpg), "jpeg", True
    else:
        jpg = ctx.game.render(size, C.X_QUALITY)
        out["jpeg"] = b"X" + struct.pack("!II", ctx.game.tick, seq) + jpg
        out["ev"].set()
        nbytes, codec, is_key = len(jpg), "jpeg", True

    encode_ms = (time.perf_counter() - t0) * 1000
    log_frame(ctx, ctx.game.tick, seq, codec, is_key, encode_ms, nbytes)
    ctx.stats.add(
        encode_ms,
        nbytes,
        is_key,
        sim_ms=stage_ctx.get("sim_ms"),
        hit_ms=stage_ctx.get("hit_ms"),
        render_ms=render_ms,
    )
    if ctx.chain is not None:
        ctx.chain_stats.encoded(encode_ms)
    return nbytes


async def emit_pixels(
    ctx: ServerContext,
    session: SessionState,
    send_fn,
    seq: int,
    fmt: str,
    size,
    data: bytes,
    snapshot=None,
) -> None:
    """WS3.5: D ran on Y, E runs on X — encode received pixels and emit."""
    if snapshot is not None:
        ctx.game.restore(snapshot, effects=False)
    ctx.chain_stats.encoded()
    out = session.out
    if ctx.x_encoder is not None and session.z_h264:
        try:
            from PIL import Image

            if fmt == "raw":
                img = Image.frombytes(
                    "RGBA", (int(size[0]), int(size[1])), data
                ).convert("RGB")
            else:
                img = Image.open(io.BytesIO(data)).convert("RGB")
            if session.force_key or out["need_key"]:
                ctx.x_encoder.force_keyframe()
                session.force_key = out["need_key"] = False
            t_enc = time.perf_counter()
            packets = ctx.x_encoder.encode(img)
            encode_ms = (time.perf_counter() - t_enc) * 1000
            nbytes, is_key = 0, False
            for payload, key in packets:
                nbytes += len(payload)
                is_key = is_key or key
                out["queue"].append(
                    b"x"
                    + bytes([1 if key else 0])
                    + struct.pack("!II", ctx.game.tick, seq)
                    + payload
                )
            if out["queue"]:
                out["ev"].set()
            log_frame(ctx, ctx.game.tick, seq, "h264", is_key, encode_ms, nbytes)
            ctx.stats.add(encode_ms, nbytes, is_key)
        except Exception as exc:
            print(f"H.264 encode of remote pixels failed ({exc!r})")
            ctx.x_encoder = None
            ctx.chain_stats.stall(ctx.game.tick)
    elif fmt != "raw":
        out["jpeg"] = b"X" + struct.pack("!II", ctx.game.tick, seq) + data
        out["ev"].set()
        log_frame(ctx, ctx.game.tick, seq, "jpeg", True, 0.0, len(data))
        ctx.stats.add(0.0, len(data), True)
    else:
        ctx.chain_stats.stall(ctx.game.tick)

    if ctx.chain is not None and ctx.chain.stream_tier == "X":
        await send_fn(P.final_message(ctx.game.tick, seq, ctx.game.snapshot()))
