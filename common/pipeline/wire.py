"""Wire message serialization and parsing for WS3.5 chains and client render."""
from __future__ import annotations

import json
import struct

from common.pipeline.chain import PipelineError, _stage

PIXELS_MARK = b"p"


def stage_message(stage, tick, seq, keys="", snapshot=None):
    """JSON for ``run stage for tick tick`` (sent to the other tier)."""
    out = {
        "t": "stage",
        "stage": _stage(stage),
        "tick": int(tick),
        "seq": int(seq),
        "keys": keys or "",
    }
    if snapshot is not None:
        out["s"] = snapshot
    return json.dumps(out)


def parse_stage(m):
    """Validated ``(stage, tick, seq, keys, snapshot)`` from a stage message."""
    stage = _stage(m.get("stage"))
    try:
        tick, seq = int(m.get("tick")), int(m.get("seq"))
    except (TypeError, ValueError):
        raise PipelineError(f"bad stage tick/seq in {m!r}") from None
    return stage, tick, seq, m.get("keys") or "", m.get("s")


def final_message(tick, seq, snapshot):
    """JSON echo of the finished tick, so Y's own copy stays current."""
    return json.dumps({"t": "final", "tick": int(tick), "seq": int(seq), "s": snapshot})


def stride_message(src, n):
    """Tell End Z how many ticks the sender skips (0 = irregular, no IDR)."""
    return json.dumps({"t": "stride", "src": str(src), "n": int(n)})


def client_state_message(tick, seq, size, snapshot):
    """JSON the client renders: ``{"t":"state","tick","seq","size","s"}``."""
    return json.dumps(
        {
            "t": "state",
            "tick": int(tick),
            "seq": int(seq),
            "size": [int(size[0]), int(size[1])],
            "s": snapshot,
        }
    )


def parse_client_state(m):
    """``(tick, seq, (w, h), snapshot)`` from a client state message."""
    try:
        tick, seq = int(m.get("tick")), int(m.get("seq"))
        size = m.get("size") or []
        width, height = int(size[0]), int(size[1])
    except (TypeError, ValueError, IndexError):
        raise PipelineError(f"bad client state message {m!r}") from None
    if not isinstance(m.get("s"), dict):
        raise PipelineError("client state message without a snapshot")
    return tick, seq, (width, height), m["s"]


def pixels_message(tick, seq, fmt, size, snapshot, data):
    """Binary D->E frame: tick/seq, a JSON head and the raw pixel payload."""
    head = json.dumps(
        {"fmt": fmt, "size": [int(size[0]), int(size[1])], "s": snapshot}
    ).encode()
    return (
        PIXELS_MARK + struct.pack("!III", int(tick), int(seq), len(head)) + head + data
    )


def parse_pixels(msg):
    """``(tick, seq, fmt, size, snapshot, data)`` or ``None`` if malformed."""
    if not isinstance(msg, (bytes, bytearray)) or msg[:1] != PIXELS_MARK:
        return None
    if len(msg) < 13:
        return None
    tick, seq, head_len = struct.unpack("!III", msg[1:13])
    head_end = 13 + head_len
    if len(msg) < head_end:
        return None
    try:
        head = json.loads(msg[13:head_end])
    except ValueError:
        return None
    size = head.get("size") or [0, 0]
    return (
        tick,
        seq,
        str(head.get("fmt") or "jpeg"),
        tuple(size),
        head.get("s"),
        msg[head_end:],
    )
