"""Simulated delay links and X/Z WebSocket transport helpers for Edge Y."""
from __future__ import annotations

import asyncio
import collections
import json
import os
import time
from websockets.exceptions import ConnectionClosed

from Edge_Y.state import GatewayContext
from common.placement import CLIENT_TIER


class DelayLine:
    """Simulated one-way network delay, order preserving.

    ``fn`` is the current sink (``xws.send`` / ``on_x_msg``). While it is None the
    line is disconnected and messages are dropped instead of piling up.
    """

    def __init__(self, name=""):
        self.name = name
        self.q, self.fn, self.delay = asyncio.Queue(), None, 0.0
        self.forward = collections.deque(maxlen=1200)

    def put(self, d):
        """Queue a message; False when it was dropped (link down or backlog)."""
        if self.fn is None or self.q.qsize() > 2000:
            return False
        self.q.put_nowait((time.monotonic() + self.delay, d))
        return True

    def clear(self):
        """Discard all currently queued messages."""
        while not self.q.empty():
            self.q.get_nowait()

    async def run(self):
        """Drain queued messages after their scheduled arrival time."""
        while True:
            t, d = await self.q.get()
            t_got = time.monotonic()
            w = t - t_got
            if w > 0:
                await asyncio.sleep(w)
            fn = self.fn
            if fn is None:
                continue
            t_fn = time.monotonic()
            try:
                await fn(d)
            except (ConnectionClosed, OSError):
                pass
            self.forward.append(
                ((t_fn - t_got) * 1000, (time.monotonic() - t_fn) * 1000)
            )

    def forward_summary(self):
        """``{n, wait_p50, fn_p50, fn_max}`` in ms for the messages seen so far."""
        if not self.forward:
            return None
        waits = sorted(x[0] for x in self.forward)
        calls = sorted(x[1] for x in self.forward)
        n = len(calls)
        return {
            "n": n,
            "wait_p50": round(waits[n // 2], 1),
            "fn_p50": round(calls[n // 2], 1),
            "fn_max": round(calls[-1], 1),
        }


def broadcast(ctx: GatewayContext, data, keyframe=True):
    """Queue a frame or control payload for each connected Z."""
    now = time.monotonic()
    ctx.y_frame_times.append(now)
    if isinstance(data, (bytes, bytearray)) and data[:1] in (b"x", b"y", b"X", b"Y"):
        ctx.y_frame_sizes.append((now, len(data)))
    dropped = False
    for slot in ctx.zs.values():
        q = slot["queue"]
        if keyframe:
            q.clear()
        q.append(data)
        if len(q) > ctx.stream_stats["queue_max"]:
            ctx.stream_stats["queue_max"] = len(q)
        if len(q) > 30:
            q.clear()
            ctx.stream_stats["drops"] += 1
            dropped = True
        slot["ev"].set()
    if dropped and isinstance(data, (bytes, bytearray)):
        # Recover queue overflow immediately with an IDR rather than waiting for GOP.
        if data[:1] == b"x" and ctx.up is not None and ctx.up.fn is not None:
            ctx.stream_stats["idr"] += 1
            ctx.up.put(json.dumps({"t": "need_idr"}))
        elif data[:1] == b"y":
            ctx.y_force_key = True


def all_h264(ctx: GatewayContext):
    """True only when every connected Z advertised H.264 support."""
    return bool(ctx.zs) and all(slot["h264"] for slot in ctx.zs.values())


def send_caps(ctx: GatewayContext):
    """Tell X whether it may send H.264 instead of JPEG."""
    caps = all_h264(ctx)
    if ctx.up is not None and ctx.up.fn is not None and caps != ctx.last_caps:
        ctx.last_caps = caps
        ctx.up.put(json.dumps({"t": "caps", "h264": caps}))
        print(f"X stream codec: {'H.264' if caps else 'JPEG'}")


def send_stream(ctx: GatewayContext):
    """Tell X to pause/resume video while Y is (or is not) in fallback."""
    on = ctx.state["mode"] == "X"
    if ctx.up is not None and ctx.up.fn is not None and on != ctx.last_stream:
        ctx.last_stream = on
        ctx.up.put(json.dumps({"t": "stream", "on": on}))
        print(
            f"[{time.strftime('%X')}] X video: "
            f"{'streaming' if on else 'paused (EDGE Y)'}"
        )


def set_stream_hold(ctx: GatewayContext, hold):
    """Pause/resume Y's own frame stream (WS5 start-handshake guard)."""
    hold = bool(hold)
    if hold != ctx.stream_hold:
        ctx.stream_hold = hold
        print(
            f"[{time.strftime('%X')}] Y stream: "
            f"{'held (start handshake)' if hold else 'resumed'}"
        )


def stream_allowed(ctx: GatewayContext):
    """Whether Y may broadcast frames right now (WS5)."""
    if ctx.stream_hold:
        return False
    if ctx.chain is not None and ctx.chain.owner("D") == CLIENT_TIER:
        return False
    runner = ctx.test_runner
    if runner is not None and runner.phase in ("starting", "paused", "finished", "error"):
        return False
    return True


def send_x_control(ctx: GatewayContext, payload):
    """Send one control message to Cloud X; False when the link is down (WS2.3)."""
    if ctx.up is None or ctx.up.fn is None:
        return False
    ctx.up.put(json.dumps(payload))
    return True


async def _lb_timeout(ctx: GatewayContext, ws, timeout_s=2.5):
    """Answer a leaderboard request that X never answered (WS3.4 guard)."""
    try:
        await asyncio.sleep(timeout_s)
    except asyncio.CancelledError:
        return
    if ctx.lb_pending.pop(ws, None) is None:
        return
    try:
        await ws.send(
            json.dumps(
                {
                    "t": "leaderboard",
                    "rows": [],
                    "error": "L did not answer within 2.5 s "
                    "(is Cloud X running the current build?)",
                }
            )
        )
    except (ConnectionClosed, OSError):
        pass


def submit_score(ctx: GatewayContext, environ=None):
    """WS3.4: L is pinned to X, so Y routes the finished match's score there."""
    env = os.environ if environ is None else environ
    name = env.get("FYP_PLAYER", "player")
    placement = ""
    source = "manual"
    if ctx.test_runner is not None and ctx.test_runner.plan is not None:
        placement = ctx.test_runner.plan.placement
        source = "test"
    entry = {
        "name": name,
        "score": int(ctx.game.score),
        "deaths": int(ctx.game.deaths),
        "workload": ctx.game.workload.name,
        "seed": ctx.game.seed,
        "placement": placement,
        "source": source,
    }
    if send_x_control(ctx, {"t": "task", "id": "L", "op": "submit", "entry": entry}):
        print(
            f"[{time.strftime('%X')}] L submit: {entry['score']} "
            f"({entry['workload']}, {source})"
        )
    else:
        print(f"[{time.strftime('%X')}] L submit skipped: Cloud X is not linked")


def send_to_z(ctx: GatewayContext, data):
    """Queue a control message for every connected Z (bypasses frame batching)."""
    count = 0
    for slot in list(ctx.zs.values()):
        slot["ctl"].append(data)
        slot["ev"].set()
        count += 1
    return count


def send_state_to_z(ctx: GatewayContext, data):
    """Queue latest-wins client_render state for Z on the droppable frame queue."""
    count = 0
    for slot in list(ctx.zs.values()):
        q = slot["queue"]
        if q:
            ctx.stream_stats["drops"] += len(q)
            q.clear()
        q.append(data)
        slot["ev"].set()
        count += 1
    return count


async def z_sender(ws, slot, lock):
    """Flush queued control and frame payloads sequentially for one Z client."""
    try:
        while True:
            await slot["ev"].wait()
            slot["ev"].clear()
            while slot["ctl"]:
                data = slot["ctl"].popleft()
                async with lock:
                    await ws.send(data)
            while slot["queue"]:
                data = slot["queue"].popleft()
                async with lock:
                    await ws.send(data)
    except (ConnectionClosed, OSError):
        pass
