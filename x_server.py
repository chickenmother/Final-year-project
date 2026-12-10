"""CLOUD X (the cloud tier) entry point and compatibility facade for Cloud_X."""
import asyncio
import csv
import os

from websockets.asyncio.server import serve

from common import config as C
from common.leaderboard import Leaderboard
from common.net import lan_ip, quiet_handshake_errors
from common.win import hires_timer
from Cloud_X import (
    X_BUILD,
    ServerContext,
    SessionState,
    apply_video,
    build_stats_payload,
    close_encode_pool,
    default_x_video,
    emit_frame,
    emit_pixels,
    encoder_name,
    handle_placement,
    handle_stage_message,
    handle_task_leaderboard,
    handle_x_message,
    handler as _handler,
    log_frame,
    reset_run_resources,
    run_chain,
    send_summary,
    x_size,
)

try:
    from common.video import H264Encoder
except ImportError:                      # PyAV not installed: JPEG only
    H264Encoder = None

CTX = ServerContext()


async def handler(ws):
    """Handle one Y->X WebSocket session against the global ``CTX``."""
    return await _handler(ws, CTX)


async def main():
    """Initialize leaderboard, logger, optional H.264 encoder, and serve X."""
    hires_timer()
    quiet_handshake_errors()
    os.makedirs("logs", exist_ok=True)
    CTX.leaderboard = Leaderboard(os.path.join("logs", "leaderboard.db"))
    print(f"L store: {os.path.abspath(CTX.leaderboard.path)} "
          f"({CTX.leaderboard.count()} row(s))")
    CTX.log_f = open(os.path.join("logs", "log_x.csv"), "w", newline="")
    CTX.log_w = csv.writer(CTX.log_f)
    CTX.log_w.writerow(["unix_time", "tick", "seq", "codec", "key",
                        "encode_ms", "frame_bytes"])

    if C.X_CODEC == "h264" and H264Encoder is not None:
        try:
            CTX.x_encoder = H264Encoder(CTX.x_video["size"], CTX.x_video["fps"],
                                        CTX.x_video["bitrate"], CTX.x_video["gop"],
                                        encoder=C.X_ENCODER,
                                        intra_refresh=C.X_INTRA_REFRESH)
            print(f"X video encoder: H.264 via {CTX.x_encoder.name} "
                  f"({CTX.x_video['size'][0]}x{CTX.x_video['size'][1]} @ "
                  f"{CTX.x_video['fps']} fps, "
                  f"{CTX.x_video['bitrate']} bps, GOP {CTX.x_video['gop']}, "
                  f"intra-refresh={'on' if C.X_INTRA_REFRESH else 'off'})")
        except Exception as exc:
            print(f"X video encoder: H.264 unavailable ({exc}); using JPEG")
            CTX.x_encoder = None
    else:
        print("X video encoder: JPEG (FYP_X_CODEC=jpeg or PyAV missing)")
    try:
        async with serve(handler, C.X_HOST, C.X_PORT, max_size=4 << 20, compression=None,
                         ping_interval=C.PING_INTERVAL, ping_timeout=C.PING_TIMEOUT):
            print(f"X ready: ws://{lan_ip()}:{C.X_PORT}  (listening on {C.X_HOST}:{C.X_PORT})")
            print(f"X tasks: {', '.join(CTX.placement_owner)} "
                  f"(placement is set by Y's router)")
            await asyncio.Future()
    finally:
        close_encode_pool(CTX)
        if CTX.x_encoder is not None:
            CTX.x_encoder.close()
        CTX.log_f.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
