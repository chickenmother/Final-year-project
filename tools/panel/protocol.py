"""Dashboard protocol payloads and message classification for the Tk panel."""
from __future__ import annotations

import json

from common.placement import PATTERN_NAMES
from common.testplan import PlanError, video_payload

CONTROLS = {"pause": "test_pause", "resume": "test_resume", "stop": "test_stop"}


def hello_payload():
    """Build the initial dashboard handshake payload."""
    return {"cmd": "hello"}


def start_payload(plan):
    """Build a ``test_start`` payload from a ``TestPlan``."""
    return {"cmd": "test_start", "plan": plan.to_dict()}


def preview_payload(plan):
    """Build a ``set_plan`` preview payload from a ``TestPlan``."""
    return {"cmd": "set_plan", "plan": plan.to_dict()}


def control_payload(action):
    """Build a ``test_pause`` / ``test_resume`` / ``test_stop`` command payload."""
    if action not in CONTROLS:
        raise ValueError(f"unknown control {action!r}")
    return {"cmd": CONTROLS[action]}


def report_payload(report_id):
    """Build a ``get_report`` request payload."""
    return {"cmd": "get_report", "id": str(report_id)}


def list_payload():
    """Build a ``list_reports`` request payload."""
    return {"cmd": "list_reports"}


def x_video_payload(preset):
    """Dashboard command that applies a preset to X at runtime (WS2.3).

    Returns ``None`` for ``current`` so X keeps the encoder it started with.
    """
    if video_payload(preset) is None:
        return None
    return {"cmd": "x_video", "preset": preset}


def x_stats_payload(on=True):
    """Build an ``x_stats`` subscription toggle payload."""
    return {"cmd": "x_stats", "on": bool(on)}


def x_stop_payload():
    """Build an ``x_stop`` command payload."""
    return {"cmd": "x_stop"}


def placement_payload(pattern):
    """Dashboard command that switches the router's placement (WS3.1/WS3.5)."""
    if isinstance(pattern, dict):
        return {"cmd": "placement", "tasks": dict(pattern)}
    if pattern not in PATTERN_NAMES:
        raise PlanError(f"placement must be one of {', '.join(PATTERN_NAMES)}")
    return {"cmd": "placement", "pattern": pattern}


def parse_message(raw):
    """Classify one dashboard frame; ``None`` for frames the panel ignores."""
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", "replace")
    try:
        message = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(message, dict):
        return None
    kind = message.get("t")
    if kind in ("hello", "report", "reports", "error"):
        return {"kind": kind, "message": message}
    if kind is None and ("test" in message or "mode" in message or "rtt" in message):
        return {"kind": "state", "message": message}
    return None
