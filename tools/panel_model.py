"""Headless logic behind the WS2.2 Tk control panel.

Kept free of tkinter and websockets so the panel's plan editing, progress
formatting and dashboard-message handling can be unit-tested without a display
or a running Middle Y.  ``tools/test_panel.py`` is the thin Tk/socket shell on
top of this module.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from common.placement import (
    PATTERN_NAMES,
    STAGES,
    describe as describe_placement,
    describe_chain,
    pattern_table,
    resolve_chain,
)
from common.testplan import (
    EVENT_KINDS,
    PLACEMENTS,
    PlanError,
    TestPlan,
    VIDEO_FPS,
    VIDEO_SIZES,
    parse_size,
    stream_every,
    video_payload,
)

DEFAULT_Y_URI = "ws://127.0.0.1:8002"
# Phases in which Y owns the run and the plan must not be edited underneath it.
BUSY_STATES = ("starting", "warmup", "running", "paused")
PLAN_FIELDS = ("name", "warmup_s", "duration_s", "seed", "workload", "mode",
               "video_preset", "placement", "input_pattern")
TIMELINE_CHARS = {"delay": "=", "mode": "M", "pattern": "i", "pause": "x"}
CONTROLS = {"pause": "test_pause", "resume": "test_resume", "stop": "test_stop"}
SUMMARY_KEYS = ("e2e", "rtt", "z_fps")
TASK_ROWS = STAGES + ("L",)          # WS3.5: editable placement rows
TIER_CHOICES = ("X", "Y")


def blank_plan(name="WS2.2 panel run"):
    """A valid starting point for the panel form."""
    return TestPlan(name=name, warmup_s=5.0, duration_s=60.0, seed=12345,
                    workload="light", mode="auto", video_preset="current",
                    input_pattern="strafe", events=[])


# -- plan editing -------------------------------------------------------

def build_plan(fields, events=(), tasks=None, x_video=None, y_video=None):
    """Turn form values (usually strings) into a validated plan.

    ``tasks`` is the per-stage table used when ``fields["placement"]`` is
    ``"custom"`` (WS3.5); ``x_video``/``y_video`` are the explicit per-tier
    video blocks (WS2.3 extension), passed through untouched when given.
    """
    raw = {key: fields[key] for key in PLAN_FIELDS if key in fields}
    raw["events"] = [dict(event) for event in events]
    if str(raw.get("placement", "")).strip().lower() == "custom" and tasks:
        raw["placement_tasks"] = {str(key).strip().upper():
                                  str(value).strip().upper()
                                  for key, value in tasks.items()}
    if x_video:
        raw["x_video"] = dict(x_video)
    if y_video:
        raw["y_video"] = dict(y_video)
    return TestPlan.from_dict(raw)


def update_plan(plan, fields):
    """Apply changed form values to ``plan``, keeping its events and table."""
    events = plan.to_dict()["events"]
    tasks = plan.placement_tasks if plan.placement == "custom" else None
    raw = plan.to_dict()
    raw.update({key: value for key, value in fields.items() if key in PLAN_FIELDS})
    return build_plan(raw, events, tasks)


def plan_text(plan):
    return json.dumps(plan.to_dict(), indent=2) + "\n"


def plan_from_text(text, source="plan"):
    if isinstance(text, str):
        text = text.lstrip("\ufeff")      # tolerate a BOM from Notepad/PowerShell
    try:
        raw = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise PlanError(f"{source}: invalid JSON ({exc})") from None
    return TestPlan.from_dict(raw)


def load_plan(path):
    path = Path(path)
    return plan_from_text(path.read_text(encoding="utf-8"), source=str(path))


def save_plan(path, plan):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(plan_text(plan), encoding="utf-8")
    return path


def plan_files(directory):
    """Sorted plan JSON files, for the panel's file picker."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.json"), key=lambda item: item.name)


def add_event(plan, at_s, kind, value=None, hold_s=None):
    """Append one timeline event and return a new validated plan."""
    kind = str(kind or "").strip().lower()
    if kind not in EVENT_KINDS:
        raise PlanError(f"event kind must be one of {', '.join(EVENT_KINDS)}")
    event = {"at_s": at_s, "kind": kind}
    if kind == "delay":
        event["delay_ms"] = 0 if value in (None, "") else value
    elif kind == "mode":
        event["mode"] = value or plan.mode
    elif kind == "pattern":
        event["pattern"] = value or plan.input_pattern
    if hold_s not in (None, ""):
        event["hold_s"] = hold_s
    return build_plan(plan.to_dict(), plan.to_dict()["events"] + [event])


def remove_event(plan, index):
    """Drop the event at ``index`` (sorted order) and return a new plan."""
    events = plan.to_dict()["events"]
    if not 0 <= int(index) < len(events):
        raise PlanError("select an event to remove")
    del events[int(index)]
    return build_plan(plan.to_dict(), events)


def event_rows(plan):
    """Rows for the panel's event list, including each event's window."""
    return [{"index": index, "at_s": f"{event.at_s:g}", "kind": event.kind,
             "label": event.label(),
             "hold": hold_label(event),
             "window": window_label(event, plan)}
            for index, event in enumerate(plan.sorted_events())]


def hold_label(event):
    """``50 s`` for a held event, ``—`` when it runs until the next one."""
    hold = getattr(event, "hold_s", None)
    return f"{hold:g} s" if hold else "—"


def window_label(event, plan):
    """``50 → 100 s`` (or ``50 → end``) for one event."""
    start = float(event.at_s)
    hold = getattr(event, "hold_s", None)
    if hold:
        return f"{start:g} → {start + float(hold):g} s"
    if event.kind == "pause":
        return f"{start:g} s"
    return f"{start:g} s → end"


def timeline_rows(plan, width=60):
    """One ASCII bar per event kind, scaled to the measurement window."""
    width = max(8, int(width))
    duration = float(plan.duration_s) or 1.0
    segments = plan.segments()
    rows = []
    for kind in EVENT_KINDS:
        cells = [" "] * width
        labels = []
        for segment in segments:
            if segment.kind != kind:
                continue
            start = max(0, min(width, int(round(width * segment.start_s / duration))))
            stop = max(0, min(width, int(round(width * segment.end_s / duration))))
            for cell in range(start, max(start + 1, stop)) if stop > start else ():
                cells[cell] = TIMELINE_CHARS.get(kind, "#")
            labels.append(f"{segment.start_s:g}-{segment.end_s:g}s "
                          f"{_segment_label(kind, segment.value)}")
        rows.append({"kind": kind, "bar": "".join(cells),
                     "labels": " | ".join(labels)})
    return rows


def timeline_legend():
    return "  ".join(f"{TIMELINE_CHARS[kind]}= {kind}" for kind in EVENT_KINDS)


def _segment_label(kind, value):
    if kind == "delay":
        return f"{int(value)} ms"
    if kind == "pause":
        return "paused"
    return str(value)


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
        "next": ((test.get("next_event") or {}).get("label")) or "-",
        "report_id": test.get("report_id") or "",
        "error": test.get("error") or "",
    }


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
        # WS5 H/G: the load a run was measured at, and which codec path each
        # tier actually used. Both have bitten us: a stress row is unreadable
        # without its overdraw, and a run was once believed to be on NVENC while
        # the encoder had silently fallen back to software.
        "load": load_cell(state),
        "decoder": decoder_cell(state),
        "y_kb": fmt(state.get("y_frame_kb"), 1),
        # Live view of the same gates the archive applies, so a bad cell is
        # visible while it runs instead of at archive time.
        "gates": gates_cell(state),
        "panels": panels_cell(state),
        "cpu": cpu_cell(state),
        "rss": rss_cell(state),
    }


HW_DECODERS = ("qsv", "cuvid", "nvdec", "d3d12va", "vaapi", "videotoolbox")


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
    """``35 / 8 / 61 %`` of one core per tier (WS5 G), ``-`` when not reported.

    Y measures itself; X reports in its 1 Hz stats and Z in every input message.
    The three machines differ, so read a tier across patterns, not X vs Z.
    """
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
    """WS3.5: ``1 crossing · state 12 kB/s · pixels 3.6 MB/s · 0 stalls``.

    Reads the counters Y publishes for the running chain; ``-`` when the run
    uses a preset (or nothing is running).
    """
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
    if crossings is None:                 # the counters also carry it
        crossings = channels.get("crossings")
    if crossings is not None:
        parts.append(f"{int(crossings)} crossing(s)")
    tier = channels.get("stream_tier") or state.get("mode") or "-"
    parts.append(f"stream {tier}")
    state_msgs = (_number(channels.get("state_msgs"))
                  + _number(x_channels.get("state_msgs")))
    pixel_msgs = (_number(channels.get("pixel_msgs"))
                  + _number(x_channels.get("pixel_msgs")))
    if state_msgs:
        kb = (_number(channels.get("state_bytes"))
              + _number(x_channels.get("state_bytes"))) / 1024
        parts.append(f"state {fmt(kb, 0)} kB")
    if pixel_msgs:
        mb = (_number(channels.get("pixel_bytes"))
              + _number(x_channels.get("pixel_bytes"))) / (1024 * 1024)
        parts.append(f"pixels {fmt(mb, 1)} MB")
    stalls = max(_number(channels.get("stalls")),
                 _number(x_channels.get("stalls")))
    parts.append(f"{int(stalls)} stall(s)")
    rate = state.get("chain_ticks_s")
    if rate is not None:                     # WS3.5 flow control, live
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
        digits = 2 if abs(_number(value)) < 1 else 1     # 0.02 ms must not read 0.0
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
    return ([f"{w}x{h}" for w, h in VIDEO_SIZES],
            [str(fps) for fps in VIDEO_FPS])


def video_command(target, size=None, fps=None):
    """Dashboard ``video`` command for one tier (WS2.3 extension).

    ``target`` is ``"x"`` or ``"y"``; ``size`` may be ``"960x540"``, a pair or
    ``None`` (keep the current size); ``fps`` is a number or ``None``.
    """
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



DISPLAY_MODES = ("auto", "fit", "fixed")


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
    """Dashboard ``display`` command: Z's window policy (WS5).

    ``auto`` follows the stream (no client-side scaling), ``fit`` clamps the
    window to Z's desktop, ``fixed`` keeps ``size`` and scales every frame.
    """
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


# -- dashboard protocol -------------------------------------------------

def hello_payload():
    return {"cmd": "hello"}


def start_payload(plan):
    return {"cmd": "test_start", "plan": plan.to_dict()}


def preview_payload(plan):
    return {"cmd": "set_plan", "plan": plan.to_dict()}


def control_payload(action):
    if action not in CONTROLS:
        raise ValueError(f"unknown control {action!r}")
    return {"cmd": CONTROLS[action]}


def report_payload(report_id):
    return {"cmd": "get_report", "id": str(report_id)}


def list_payload():
    return {"cmd": "list_reports"}


def x_video_payload(preset):
    """Dashboard command that applies a preset to X at runtime (WS2.3).

    ``None`` for ``current``: X keeps the encoder it started with.
    """
    if video_payload(preset) is None:
        return None
    return {"cmd": "x_video", "preset": preset}


def x_stats_payload(on=True):
    return {"cmd": "x_stats", "on": bool(on)}


def x_stop_payload():
    return {"cmd": "x_stop"}


def placement_payload(pattern):
    """Dashboard command that switches the router's placement (WS3.1).

    ``pattern`` may be a preset name or a full task table (WS3.5).
    """
    if isinstance(pattern, dict):
        return {"cmd": "placement", "tasks": dict(pattern)}
    if pattern not in PATTERN_NAMES:
        raise PlanError(f"placement must be one of {', '.join(PATTERN_NAMES)}")
    return {"cmd": "placement", "pattern": pattern}


def tasks_for(plan):
    """Per-stage table to prefill the editor for a plan (WS3.5)."""
    if plan.placement == "custom" and plan.placement_tasks:
        return dict(plan.placement_tasks)
    return preset_tasks(plan.placement)


def preset_tasks(name):
    """Task table for a preset name (all-Cloud for ``legacy``)."""
    table = pattern_table(name) if str(name).lower() != "legacy" else None
    if table:
        return dict(table)
    return {stage: "X" for stage in TASK_ROWS if stage != "L"} | {"L": "X"}


def stage_title(task):
    """Short label for a task row, e.g. ``A simulation``."""
    from common.placement import STAGE_LABELS
    label = STAGE_LABELS.get(task, "leaderboard")
    return f"{task} {label}"


def chain_summary(tasks):
    """Cost label for the panel: crossings, channel kinds, stream tier."""
    if not tasks:
        return "legacy whole-pipeline (no placement)"
    chain = resolve_chain(tasks)
    parts = [f"{len(chain['crossings'])} crossing(s)"]
    kinds = sorted({item["kind"] for item in chain["crossings"]})
    if kinds:
        parts.append("/".join(kinds))
    parts.append(f"stream from {chain['stream_tier']}")
    if chain["pixel_channel"]:
        parts.append("pixels channel (D≠E)")
    return " · ".join(parts)


def chain_description(tasks):
    return describe_chain(tasks) if tasks else describe_placement({})


# -- graph + report folders (WS4.2) -------------------------------------

def live_sample(state):
    """One graph sample from Y's state push (same keys as a report sample).

    Returns ``None`` outside a run, so the panel only plots real measurements.
    """
    view = progress(state or {})
    if view["state"] not in ("warmup", "running", "paused"):
        return None
    state = state or {}
    z_stats = state.get("z_stats") or {}
    return {
        "t": round(_number(view.get("elapsed_s")), 2),
        "e2e": _number(state.get("e2e")),
        "rtt": _number(state.get("rtt")),
        "delay": _number(state.get("delay_ms")),
        "rtt_zy": _number(state.get("rtt_zy")),
        "x_fps": _number(state.get("x_fps")),
        "y_fps": _number(state.get("y_fps")),
        "z_fps": _number(z_stats.get("fps")),
        "mode": state.get("mode") or "",
        "paused": bool(state.get("paused")),
    }


def graph_caption(report, live=False):
    """One-line caption above the graph: ``<id> · <plan> · <summary>``."""
    if not report:
        return "live (no run yet)" if live else "-"
    plan = report.get("plan") or {}
    parts = [str(report.get("id") or "live")]
    name = plan.get("name") or report.get("name")
    if name:
        parts.append(str(name))
    if plan.get("placement"):
        parts.append(str(plan["placement"]))
    summary = summary_line(report.get("summary"))
    if summary and summary != "-":
        parts.append(summary)
    return " · ".join(parts)


def report_folder(report_or_meta, root):
    """Local folder holding a report: per-run folder, else the report dir.

    Falls back to ``<root>/logs/reports`` when the metadata carries no path, so
    **Browse** always has something to open.
    """
    meta = report_or_meta or {}
    for key in ("folder", "file"):
        value = meta.get(key)
        if value:
            path = Path(value)
            return path if key == "folder" else path.parent
    return Path(root) / "logs" / "reports"


def report_png(report_or_meta, root):
    """Path of the run graph PNG next to a report (whether or not it exists)."""
    meta = report_or_meta or {}
    report_id = str(meta.get("id") or meta.get("file") or "graph")
    return report_folder(meta, root) / f"{Path(report_id).stem}.png"


def save_graph(report, path, width=900, height=430):
    """Write a report's graph to ``path`` (thin wrapper over common.graph)."""
    from common import graph

    return graph.png(report, Path(path), width=width, height=height)


def graph_geometry(samples, width, height, events=None):
    """Geometry for the panel's Canvas (shared with the PNG renderer)."""
    from common import graph

    return graph.scale(samples, width, height, events)



def parse_message(raw):
    """Classify one dashboard frame; ``None`` for frames the panel ignores.

    Returns ``{"kind": "state"|"hello"|"report"|"reports"|"error",
    "message": {...}}`` and keeps the raw message so the caller can use any
    field it needs.
    """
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
    if kind is None and ("test" in message or "mode" in message or
                         "rtt" in message):
        return {"kind": "state", "message": message}
    return None


# -- reports ------------------------------------------------------------

def summary_line(summary):
    parts = []
    for key in SUMMARY_KEYS:
        stats = (summary or {}).get(key) or {}
        if stats.get("n"):
            parts.append(f"{key} p50 {fmt(stats.get('p50'), 1)}")
    return ", ".join(parts) or "-"


def report_rows(reports):
    rows = []
    for report in reports or []:
        when = " ".join(part for part in (report.get("date"),
                                          report.get("time")) if part)
        rows.append({"id": report.get("id") or "-",
                     "when": when or "-",
                     "name": report.get("name") or "-",
                     "detail": summary_line(report.get("summary"))})
    return rows


def report_csv(report):
    """CSV text of a report's samples (mirrors common/report.write)."""
    fields = []
    for sample in (report or {}).get("samples", []):
        for key in sample:
            if key not in fields:
                fields.append(key)
    fields = fields or ["t"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore",
                            lineterminator="\n")
    writer.writeheader()
    for sample in (report or {}).get("samples", []):
        writer.writerow(sample)
    return out.getvalue()


# -- End Z window -------------------------------------------------------

def y_host(uri):
    """Host part of a dashboard URI, used as End Z's FYP_Y_IP."""
    text = str(uri or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    host = text.split("/", 1)[0]
    if host.startswith("["):
        return host.split("]", 1)[0].lstrip("[")
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def z_env(base_env, uri):
    env = dict(base_env or {})
    env["FYP_TEST"] = "1"
    env["FYP_Y_IP"] = y_host(uri) or "127.0.0.1"
    env.pop("SDL_VIDEODRIVER", None)      # Z is the only tier needing a display
    return env


def z_command(root, python=None):
    root = Path(root)
    exe = Path(python) if python else root / "venv" / "Scripts" / "python.exe"
    return [str(exe), "-u", "z_client.py"]


