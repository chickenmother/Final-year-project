"""Plan editing, timeline formatting, and task-placement model for the test panel.

Kept free of tkinter and websockets so all logic can be unit-tested headless.
"""
from __future__ import annotations

import json
from pathlib import Path

from common.placement import (
    STAGE_LABELS,
    STAGES,
    describe as describe_placement,
    describe_chain,
    pattern_table,
    resolve_chain,
)
from common.testplan import (
    EVENT_KINDS,
    PlanError,
    TestPlan,
)

PLAN_FIELDS = ("name", "warmup_s", "duration_s", "seed", "workload", "mode",
               "video_preset", "placement", "input_pattern")
TIMELINE_CHARS = {"delay": "=", "mode": "M", "pattern": "i", "pause": "x"}
TASK_ROWS = STAGES + ("L",)          # WS3.5: editable placement rows
TIER_CHOICES = ("X", "Y")


def blank_plan(name="WS2.2 panel run"):
    """A valid starting point for the panel form."""
    return TestPlan(name=name, warmup_s=5.0, duration_s=60.0, seed=12345,
                    workload="light", mode="auto", video_preset="current",
                    input_pattern="strafe", events=[])


# -- plan editing -------------------------------------------------------

def build_plan(fields, events=(), tasks=None, x_video=None, y_video=None,
               render_overdraw=None, client_overdraw=None):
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
    if render_overdraw is not None:
        raw["render_overdraw"] = render_overdraw
    if client_overdraw is not None:
        raw["client_overdraw"] = client_overdraw
    return TestPlan.from_dict(raw)


def update_plan(plan, fields):
    """Apply changed form values to ``plan``, keeping its events and table."""
    events = plan.to_dict()["events"]
    tasks = plan.placement_tasks if plan.placement == "custom" else None
    raw = plan.to_dict()
    raw.update({key: value for key, value in fields.items() if key in PLAN_FIELDS})
    return build_plan(
        raw,
        events,
        tasks,
        plan.x_video,
        plan.y_video,
        render_overdraw=plan.render_overdraw,
        client_overdraw=plan.client_overdraw,
    )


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


# -- task placement -----------------------------------------------------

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
