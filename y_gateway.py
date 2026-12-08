"""EDGE Y entry point and compatibility facade for Edge_Y."""
from __future__ import annotations

import asyncio
import csv
import os
import time
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from common import config as C
from common import report as report_mod
from common.net import lan_ip, quiet_handshake_errors
from common.win import hires_timer
from Edge_Y import (
    CHAIN_TIMEOUT,
    CLIENT_RENDER_PATTERN,
    PAUSE_LIMIT_S,
    PIXELS_RAW,
    REPORT_DIR,
    SAFE_TESTS,
    TICK,
    Y_BUILD,
    DelayLine,
    GatewayContext,
    TestRunner,
    dash_handler as _dash_handler,
    on_x_msg as _on_x_msg,
    ping_loop as _ping_loop,
    send_stream as _send_stream,
    tick_loop as _tick_loop,
    x_session as _x_session,
    z_handler as _z_handler,
)

try:
    from common.video import H264Encoder
except ImportError:  # PyAV not installed: JPEG fallback
    H264Encoder = None

ctx = GatewayContext()


async def main(context: GatewayContext | None = None):
    """Start Edge Y servers, background loops, and the X uplink session loop."""
    hires_timer()
    quiet_handshake_errors()
    active = ctx if context is None else context
    os.makedirs("logs", exist_ok=True)
    os.makedirs(REPORT_DIR, exist_ok=True)
    active.test_runner = TestRunner(REPORT_DIR, ctx=active)
    active.state["reports"] = report_mod.list_reports(REPORT_DIR)
    active.log_f = open(os.path.join("logs", "log_y.csv"), "w", newline="")
    active.log_w = csv.writer(active.log_f)
    active.log_w.writerow(
        [
            "unix_time",
            "mode",
            "rtt_ms",
            "injected_delay_ms",
            "e2e_ms_from_Z",
            "rtt_zy_ms_from_Z",
            "x_link",
        ]
    )

    if C.Y_CODEC == "h264" and H264Encoder is not None:
        try:
            active.y_encoder = H264Encoder(
                active.y_video["size"],
                active.y_video["fps"],
                active.y_video["bitrate"],
                active.y_video["gop"],
                encoder=C.Y_ENCODER,
            )
            print(
                f"Y fallback encoder: H.264 via {active.y_encoder.name} "
                f"({active.y_video['size'][0]}x{active.y_video['size'][1]} @ "
                f"{active.y_video['fps']} fps, {active.y_video['bitrate']} bps)"
            )
        except Exception as exc:
            print(f"Y fallback encoder: H.264 unavailable ({exc}); using JPEG")
            active.y_encoder = None
    else:
        print("Y fallback encoder: JPEG (FYP_Y_CODEC=jpeg or PyAV missing)")

    active.up, active.down = DelayLine("up"), DelayLine("down")
    loops = [
        asyncio.create_task(c)
        for c in (
            active.up.run(),
            active.down.run(),
            _tick_loop(active),
            _ping_loop(active),
        )
    ]
    try:
        async with serve(
            lambda ws: _z_handler(active, ws),
            C.Y_HOST,
            C.Y_PORT_Z,
            max_size=4 << 20,
            compression=None,
            ping_interval=C.PING_INTERVAL,
            ping_timeout=C.PING_TIMEOUT,
        ), serve(
            lambda ws: _dash_handler(active, ws),
            C.Y_HOST,
            C.Y_PORT_DASH,
            max_size=4 << 20,
            compression=None,
            ping_interval=C.PING_INTERVAL,
            ping_timeout=C.PING_TIMEOUT,
        ):
            print(
                f"Y ready: Z -> ws://{lan_ip()}:{C.Y_PORT_Z}   "
                f"dashboard -> ws://{lan_ip()}:{C.Y_PORT_DASH}"
            )
            while True:
                try:
                    await _x_session(active)
                    print("X link closed")
                except (OSError, ConnectionClosed) as exc:
                    if active.state["linked"]:
                        print(
                            f"[{time.strftime('%X')}] X link down ({exc!r}); "
                            f"retrying quietly"
                        )
                except Exception as exc:
                    print(f"X link error ({exc!r})")
                active.state["linked"] = False
                if active.state["mode"] != "Y":
                    active.state["mode"] = "Y"
                    active.y_force_key = True
                    print(
                        f"[{time.strftime('%X')}] SWITCH X -> Y (cloud link lost)"
                    )
                    _send_stream(active)
                await asyncio.sleep(C.RECONNECT_S)
    finally:
        for task in loops:
            task.cancel()
        await asyncio.gather(*loops, return_exceptions=True)
        if active.y_encoder is not None:
            active.y_encoder.close()
        active.log_f.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
