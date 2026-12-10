"""Live telemetry formatting and UI control-state helpers for the Tk panel.

Kept free of tkinter and websockets so all logic can be unit-tested headless.
Protocol and graph/report/End-Z helpers live in ``tools.panel.protocol`` and
``tools.panel.reports`` and are re-exported here for backwards compatibility.
"""
from __future__ import annotations

from common.placement import PATTERNS, describe as describe_placement
from common.testplan import (
    PlanError,
    VIDEO_FPS,
    VIDEO_SIZES,
    parse_size,
    stream_every,
)

DEFAULT_Y_URI = "ws://127.0.0.1:8002"
# Phases in which Y owns the run and the plan must not be edited underneath it.
BUSY_STATES = ("starting", "warmup", "running", "paused")
HW_DECODERS = ("qsv", "cuvid", "nvdec", "d3d12va", "vaapi", "videotoolbox")
DISPLAY_MODES = ("auto", "fit", "fixed")


# -- live state ---------------------------------------------------------

def fmt(value, digits=0):
    if value is None:
        return "-"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _number(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def phase(state):
    test = (state or {}).get("test") or {}
    return test.get("state") or "idle"


def progress(state):
    """Progress-bar model for one Y state push."""
    test = (state or {}).get("test") or {}
    current = test.get("state") or "idle"
    duration = _number(test.get("duration_s"))
    elapsed = _number(test.get("elapsed_s"))
    remaining = _number(test.get("remaining_s"))
    fraction = _number(test.get("progress"))
    next_event = ((test.get("next_event") or {}).get("label")) or ""
    next_test = str((state or {}).get("next_test") or "").strip()
    if next_event and next_test:
        next_label = f"{next_event} \u00b7 next: {next_test}"
    elif next_event:
        next_label = next_event
    elif next_test:
        next_label = next_test
    else:
        next_label = "-"
    if current == "warmup":
        label = f"warm-up {fmt(test.get('warmup_left_s'), 1)} s left"
    elif current in ("running", "paused"):
        label = f"{current} {fmt(elapsed, 1)}/{fmt(duration, 1)} s"
    elif test.get("error"):
        label = f"error: {test['error']}"
    elif current == "finished":
        label = f"finished after {fmt(elapsed, 1)} s"
    else:
        label = current
    return {
        "state": current,
        "label": label,
        "progress": max(0.0, min(1.0, fraction)),
        "elapsed_s": elapsed,
        "remaining_s": remaining,
        "elapsed": f"{fmt(elapsed, 1)} s",
        "remaining": f"{fmt(remaining, 1)} s",
        "next": next_label,
        "report_id": test.get("report_id") or "",
        "error": test.get("error") or "",
    }


_PLACEMENT_TITLES = {
    "all_cloud": "All Cloud",
    "offload_ab": "Offload A/B",
    "offload_de": "Offload D/E",
    "all_edge": "All Edge",
    "client_render": "Client Render",
    "legacy": "Legacy",
}


def placement_label(pattern, tasks=None):
    """Human-readable placement name (e.g. ``All Cloud``) from pattern or A-E table."""
    key = str(pattern or "").strip().lower()
    if key and key != "custom" and key in _PLACEMENT_TITLES:
        return _PLACEMENT_TITLES[key]
    if isinstance(tasks, dict) and tasks:
        norm = {str(k).strip().upper(): str(v).strip().upper()
                for k, v in tasks.items()}
        for pat_key, table in PATTERNS.items():
            if table and all(norm.get(s) == table[s] for s in ("A", "B", "C", "D", "E")):
                return _PLACEMENT_TITLES.get(pat_key, pat_key)
        if (norm.get("A") == "X" and norm.get("B") == "X" and norm.get("C") == "X"
                and norm.get("D") == "Y" and norm.get("E") == "Y"):
            return "Offload D/E"
        return "Custom"
    if key == "custom":
        return "Custom"
    return "Legacy"


def placement_name(state):
    """Readable active placement name for the telemetry strip and Overview tab."""
    if not state:
        return "-"
    pattern = state.get("placement_pattern")
    tasks = state.get("placement")
    if not pattern and not tasks:
        return "-"
    return placement_label(pattern, tasks)


def stream_res_hz(state):
    """Format active resolution and frame rate (e.g. ``1920x1080 @ 60 Hz``)."""
    state = state or {}
    pattern = str(state.get("placement_pattern") or "").strip().lower()
    mode = str(state.get("mode") or "").strip().upper()
    x_video = state.get("x_video") or {}
    y_video = state.get("y_video") or {}
    z_display = state.get("z_display") or {}
    if pattern == "all_edge" or mode == "Y":
        candidates = (y_video, x_video, z_display)
    elif pattern == "client_render" or mode == "Z":
        candidates = (y_video, z_display, x_video)
    else:
        candidates = (x_video, y_video, z_display)
    for block in candidates:
        size = block.get("size") or []
        fps = block.get("fps")
        if len(size) == 2 and size[0] and size[1]:
            if fps:
                return f"{int(size[0])}x{int(size[1])} @ {int(fps)} Hz"
            return f"{int(size[0])}x{int(size[1])}"
    return "-"


def metrics(state):
    """Formatted live metrics (Y state + X/Z stats) for the panel labels."""
    state = state or {}
    z_stats = state.get("z_stats") or {}
    x_stats = state.get("x_stats") or {}
    return {
        "mode": state.get("mode") or "-",
        "linked": "yes" if state.get("linked") else "no",
        "paused": "yes" if state.get("paused") else "no",
        "rtt": fmt(state.get("rtt")),
        "delay": fmt(state.get("delay_ms")),
        "e2e": fmt(state.get("e2e")),
        "e2e_raw": fmt(state.get("e2e_raw")),
        "z": "attached" if state.get("z_connected") else "absent",
        "z_display": display_label(state.get("z_display")),
        "rtt_zy": fmt(state.get("rtt_zy")),
        "x_fps": fmt(state.get("x_fps"), 1),
        "y_fps": fmt(state.get("y_fps"), 1),
        "z_fps": fmt(z_stats.get("fps"), 1),
        "x_encode": fmt(x_stats.get("encode_p50"), 1),
        "x_encode_p95": fmt(x_stats.get("encode_p95"), 1),
        "x_kf": fmt(x_stats.get("keyframes_s"), 2),
        "x_kb": fmt(x_stats.get("frame_kb"), 1),
        "x_video": video_label(state.get("x_video")),
        "y_video": video_label(state.get("y_video")),
        "stream_res": stream_res_hz(state),
        "placement_name": placement_name(state),
        "placement": describe_placement(state.get("placement")),
        "chain": chain_line(state),
        "task_sim": task_line(state.get("task_stats"), "sim"),
        "task_hit": task_line(state.get("task_stats"), "hit"),
        "task_render": task_line(state.get("task_stats"), "render"),
        "task_encode": task_line(state.get("task_stats"), "encode"),
        "offload": offload_line(state.get("offload")),
        "z_decode": fmt(z_stats.get("decode"), 1),
        "z_render": fmt(z_stats.get("render"), 1),
        "z_present": fmt(z_stats.get("present"), 1),
        "load": load_cell(state),
        "decoder": decoder_cell(state),
        "y_kb": fmt(state.get("y_frame_kb"), 1),
        "gates": gates_cell(state),
        "panels": panels_cell(state),
        "cpu": cpu_cell(state),
        "rss": rss_cell(state),
    }


def load_cell(state):
    """``x2 / x32`` - the render load Y and the client were running with."""
    state = state or {}
    y_load = state.get("render_overdraw", 1)
    z_load = state.get("client_overdraw", y_load)
    return f"x{y_load} / x{z_load}"


def decoder_cell(state):
    """``h264_qsv (hw)`` - the decoder End Z reported, marked hardware or not."""
    name = str((state or {}).get("z_decoder") or "").strip()
    if not name:
        return "-"
    hardware = any(tag in name.lower() for tag in HW_DECODERS)
    return f"{name} ({'hw' if hardware else 'sw'})"


def gates_cell(state, min_z_fps=57.0):
    """Live ``ok`` / ``⚠ ...`` against the same gates the archive applies."""
    state = state or {}
    z_stats = state.get("z_stats") or {}
    problems = []
    if not state.get("rtt"):
        problems.append("rtt 0")
    z_fps = z_stats.get("fps")
    if z_fps is not None and float(z_fps) < float(min_z_fps):
        problems.append(f"z_fps {float(z_fps):.0f}<{float(min_z_fps):.0f}")
    if state.get("stalls"):
        problems.append(f"{int(state['stalls'])} stalls")
    if not state.get("z_connected"):
        problems.append("no Z")
    return "ok" if not problems else "⚠ " + "; ".join(problems)


def panels_cell(state):
    """Number of control panels attached to this Y (two panels = mixed views)."""
    count = int((state or {}).get("panels") or 1)
    return str(count) if count <= 1 else f"{count} ⚠"


def cpu_cell(state):
    """``35 / 8 / 61 %`` of one core per tier (WS5 G), ``-`` when not reported."""
    state = state or {}
    x_stats = state.get("x_stats") or {}
    z_stats = state.get("z_stats") or {}
    parts = []
    for value in (x_stats.get("cpu_avg"), state.get("cpu_y"), z_stats.get("cpu")):
        parts.append("-" if value is None else f"{float(value) * 100:.0f}")
    return " / ".join(parts) + " %"


def rss_cell(state):
    """``85 / 70 / 82 MB`` resident memory per tier (WS5 G), ``-`` if unknown."""
    state = state or {}
    x_stats = state.get("x_stats") or {}
    z_stats = state.get("z_stats") or {}
    parts = []
    for value in (x_stats.get("rss_mb"), state.get("rss_y"), z_stats.get("rss")):
        parts.append("-" if value is None else f"{float(value):.0f}")
    return " / ".join(parts) + " MB"


def offload_line(info):
    """``61 KB/s · 74 kB`` for the Offload A/B state upload."""
    info = info or {}
    if not info.get("n") and not info.get("total"):
        return "-"
    rate = fmt(info.get("kb_s"), 1)
    total = _number(info.get("total")) / 1024
    return f"{rate} KB/s · {fmt(total, 0)} kB"


def chain_line(state):
    """WS3.5: ``1 crossing · state 12 kB/s · pixels 3.6 MB/s · 0 stalls``."""
    state = state or {}
    warning = str(state.get("chain_warning") or "")
    if warning:
        return "⚠ " + warning
    channels = state.get("channels") or {}
    x_channels = state.get("x_channels") or {}
    if not channels and not x_channels:
        return "-"
    parts = []
    crossings = state.get("chain_crossings")
    if crossings is None:
        crossings = channels.get("crossings")
    if crossings is not None:
        parts.append(f"{int(crossings)} crossing(s)")
    tier = channels.get("stream_tier") or state.get("mode") or "-"
    parts.append(f"stream {tier}")
    state_msgs = _number(channels.get("state_msgs")) + _number(x_channels.get("state_msgs"))
    pixel_msgs = _number(channels.get("pixel_msgs")) + _number(x_channels.get("pixel_msgs"))
    if state_msgs:
        kb = (_number(channels.get("state_bytes")) + _number(x_channels.get("state_bytes"))) / 1024
        parts.append(f"state {fmt(kb, 0)} kB")
    if pixel_msgs:
        mb = (
            _number(channels.get("pixel_bytes")) + _number(x_channels.get("pixel_bytes"))
        ) / (1024 * 1024)
        parts.append(f"pixels {fmt(mb, 1)} MB")
    stalls = max(_number(channels.get("stalls")), _number(x_channels.get("stalls")))
    parts.append(f"{int(stalls)} stall(s)")
    rate = state.get("chain_ticks_s")
    if rate is not None:
        parts.append(f"{fmt(rate, 1)} tick/s")
    timeouts = int(_number(state.get("chain_timeouts")))
    if timeouts:
        parts.append(f"⚠ {timeouts} timeout(s)")
    return " · ".join(parts)


def task_line(task_stats, task):
    """``X 1.2 / Y 0.4`` style p50 for one task across tiers."""
    tiers = (task_stats or {}).get(task) or {}
    parts = []
    for tier in ("X", "Y"):
        value = (tiers.get(tier) or {}).get("p50")
        if value is None:
            continue
        digits = 2 if abs(_number(value)) < 1 else 1
        parts.append(f"{tier} {fmt(value, digits)}")
    return " / ".join(parts) or "-"


def video_label(applied):
    """Compact description of a tier's applied video settings (WS2.3)."""
    if not applied:
        return "-"
    size = applied.get("size") or []
    dims = f"{size[0]}x{size[1]}" if len(size) == 2 else "?"
    text = f"{dims} GOP {applied.get('gop')}"
    fps = applied.get("fps")
    if fps:
        text = f"{dims} @ {fps} fps · GOP {applied.get('gop')}"
    return text + (" intra" if applied.get("intra_refresh") else "")


def video_choices():
    """``(["1920x1080", ...], ["60", "30", ...])`` for the panel combos."""
    return ([f"{w}x{h}" for w, h in VIDEO_SIZES], [str(fps) for fps in VIDEO_FPS])


def video_command(target, size=None, fps=None):
    """Dashboard ``video`` command for one tier (WS2.3 extension)."""
    target = str(target or "").strip().lower()
    if target not in ("x", "y"):
        raise PlanError("video target must be 'x' or 'y'")
    payload = {"cmd": "video", "target": target}
    if size not in (None, ""):
        width, height = parse_size(size)
        payload["size"] = [width, height]
    if fps not in (None, ""):
        payload["fps"] = int(fps)
        payload["stream_every"] = stream_every(int(fps))
    return payload


def display_label(display):
    """``1920x1080 auto`` — the window policy Z reports (WS5)."""
    display = display or {}
    mode = display.get("mode")
    if not mode:
        return "-"
    size = display.get("size") or []
    dims = f"{size[0]}x{size[1]}" if len(size) == 2 else "?"
    return f"{dims} {mode}"


def display_command(mode, size=None):
    """Dashboard ``display`` command: Z's window policy (WS5)."""
    mode = str(mode or "auto").strip().lower()
    if mode not in DISPLAY_MODES:
        raise PlanError("display mode must be auto, fit or fixed")
    payload = {"cmd": "display", "mode": mode}
    if mode == "fixed" and size not in (None, ""):
        width, height = parse_size(size)
        payload["size"] = [width, height]
    return payload


def buttons(current):
    """Which controls make sense in ``current`` (a test phase name)."""
    current = current or "idle"
    busy = current in BUSY_STATES
    return {
        "start": not busy,
        "pause": current in ("warmup", "running"),
        "resume": current == "paused",
        "stop": busy,
        "edit": not busy,
    }


# Backwards-compatible re-exports from sibling panel model modules
from tools.panel.protocol import (  # noqa: E402, F401
    CONTROLS,
    control_payload,
    hello_payload,
    list_payload,
    parse_message,
    placement_payload,
    preview_payload,
    report_payload,
    start_payload,
    x_stats_payload,
    x_stop_payload,
    x_video_payload,
)
from tools.panel.reports import (  # noqa: E402, F401
    SUMMARY_KEYS,
    graph_caption,
    graph_geometry,
    live_sample,
    report_csv,
    report_folder,
    report_png,
    report_rows,
    save_graph,
    summary_line,
    y_host,
    z_command,
    z_env,
)
