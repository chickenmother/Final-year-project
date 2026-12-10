"""Report classification, dataset loading, pooling, and metric math for results tables."""
from __future__ import annotations

import statistics

import common.compare as cmp
import common.report as report_mod

from tools.results.registry import (
    CENSOR_SHADOW_MS,
    EXTRA,
    PLACEMENTS,
    ROOT,
)


def is_local(report):
    """A local floor: one machine, no network, no tier to attribute."""
    return ((report.get("environment") or {}).get("placement") or "") == "local"


def local_host(report):
    """Which machine a floor was measured on: two hosts must never pool.

    A floor is a property of the box, not of the study: 0.9 ms on the edge PC and
    1.4 ms on the weak laptop are two rows, and averaging them would describe a
    machine that does not exist.
    """
    env = report.get("environment") or {}
    reason = str(env.get("reason") or "")
    if " on " in reason:
        return reason.split(" on ", 1)[1].strip()
    name = str((report.get("plan") or {}).get("name") or "")
    if " on " in name:  # "local floor on <host> (...)"
        return name.split(" on ", 1)[1].split(" (", 1)[0].strip()
    return "—"  # a report from before the host was named


def dash(value, digits=1):
    """A number for a table cell, or an em dash when the field is absent."""
    if value is None or value == "":
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def median(values):
    clean = [v for v in values if v is not None]
    return statistics.median(clean) if clean else None


def placement_of(report):
    placement = ((report.get("plan") or {}).get("placement") or "").lower()
    return PLACEMENTS.get(placement, placement or "—")


def video_of(report):
    """``1280x720 @ 60 Hz`` from what the encoder applied, not what was asked."""
    env = report.get("environment") or {}
    for block in (env.get("video_applied_y"), env.get("video_applied")):
        if block and block.get("size"):
            size = block["size"]
            fps = block.get("fps")
            text = f"{int(size[0])}x{int(size[1])}"
            return f"{text} @ {int(fps)} Hz" if fps else text
    return "—"


def condition_of(report):
    """``100 ms injected`` / ``300 ms spike (5 s @ t=25 s)`` / ``none (real link)``."""
    events = [
        e for e in ((report.get("plan") or {}).get("events") or [])
        if e.get("kind") == "delay"
    ]
    if not events:
        return "none (real link)"
    spikes = [e for e in events if e.get("hold_s")]
    if spikes:
        e = spikes[0]
        return (
            f"{int(e.get('delay_ms') or 0)} ms spike "
            f"({float(e['hold_s']):g} s @ t={float(e.get('at_s') or 0):g} s)"
        )
    base = max(int(e.get("delay_ms") or 0) for e in events)
    return f"{base} ms injected"


def load_of(report):
    env = report.get("environment") or {}
    return max(
        int(env.get("render_overdraw") or 1),
        int(env.get("client_overdraw") or 1),
    )


def workload_of(report):
    """The load axis as one value: ``medium``, ``heavy`` or ``stress (raster xN)``."""
    load = load_of(report)
    if load > 1:
        return f"stress (raster ×{load})"
    return ((report.get("plan") or {}).get("workload") or "medium").lower()


def run_row(report):
    summary = report.get("summary") or {}
    # One source of truth: the flattened, repaired view that `validity` judges.
    # Reading the stored summary here is what let a cell print e2e 0.0 ms (never
    # measured) while the gate called the same row "e2e not measured".
    flat = cmp.summarise(report)
    problems = cmp.validity(flat)
    return {
        "e2e": flat.get("e2e_p50"),
        "p90": flat.get("e2e_p90"),
        "max": flat.get("e2e_max"),
        "z_fps": flat.get("z_fps"),
        "ticks": flat.get("ticks_per_s"),
        "censored": flat.get("e2e_censored"),
        "render": flat.get("render_z"),  # a local floor renders on Z
        "cpu_x": (summary.get("cpu_x") or {}).get("p50"),
        "cpu_y": (summary.get("cpu_y") or {}).get("p50"),
        "cpu_z": (summary.get("cpu_z") or {}).get("p50"),
        "rss_x": (summary.get("rss_x") or {}).get("p50"),
        "rss_y": (summary.get("rss_y") or {}).get("p50"),
        "rss_z": (summary.get("rss_z") or {}).get("p50"),
        "valid": not problems,
        "reason": "; ".join(problems),
    }


def collect(dataset):
    """Every run of one archived dataset, with the fields the tables need."""
    base = ROOT / "docs" / "reports" / dataset / "runs"
    runs = []
    if not base.is_dir():
        return runs
    for path in sorted(base.glob("*/*.json")):
        try:
            report = report_mod.load(str(base), path.stem)
        except Exception:
            continue
        if not cmp.load_applied(report):
            continue  # the declared render load was not applied
        runs.append(
            {
                "id": report.get("id") or path.stem,
                "report": report,
                "row": run_row(report),
                "dataset": dataset,
            }
        )
    return runs


def combinations(runs):
    """One row per combination: placement x video x workload x condition.

    Only the ×32 raster level counts as the ``stress`` value; the other levels
    (×2 … ×64) are points on the load curves, not combinations of their own.
    """
    cells = {}
    for entry in runs:
        report = entry["report"]
        if is_local(report):  # the floor has its own table, not a placement row
            continue
        load = load_of(report)
        if load not in (1, 32):
            continue
        key = (
            placement_of(report),
            video_of(report),
            workload_of(report),
            condition_of(report),
        )
        cells.setdefault(key, []).append(entry)
    return cells


def wire_mbps(report, row):
    """kbit/s on the link the pattern actually pays for - derived, not configured."""
    env = report.get("environment") or {}
    placement = placement_of(report)
    fps = row.get("z_fps") or 0.0
    frames = env.get("frame_kb") or {}
    if placement in ("All Cloud", "Offload A/B") and frames.get("x"):
        return frames["x"] * 8.192 * fps
    if placement == "All Edge" and frames.get("y"):
        return frames["y"] * 8.192 * fps
    channels = env.get("channels") or {}
    messages = channels.get("state_msgs") or 0
    if messages:
        per_message = channels.get("state_bytes", 0) / messages
        rate = row.get("ticks") or fps  # a chain's state rate is its tick rate
        if not rate or rate <= 0:
            return None  # a rollback must not print a negative rate
        return per_message * 8 * rate / 1e3
    if frames.get("y"):
        if not fps or fps <= 0:
            return None
        return frames["y"] * 8192 * fps / 1e6
    return None


def e2e_cell(rows):
    """The cell's e2e, prefixed with a floor sign when the median may be a floor."""
    values = [r["e2e"] for r in rows if r["e2e"] is not None]
    value = dash(median(values)) if values else "—"
    censored = sum((r.get("censored") or 0) for r in rows)
    if value != "—" and censored and values:
        if median(values) >= CENSOR_SHADOW_MS:
            return "≥" + value
    return value


def session_mark(entries):
    """' †' when the cell was measured by an extra session rather than the main one."""
    return " †" if any(e.get("dataset") in EXTRA for e in entries) else ""
