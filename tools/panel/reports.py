"""Graph, report formatting/CSV, and End Z launcher helpers for the Tk panel."""
from __future__ import annotations

import csv
import io
from pathlib import Path

SUMMARY_KEYS = ("e2e", "rtt", "z_fps")


def live_sample(state):
    """One graph sample from Y's state push (same keys as a report sample).

    Returns ``None`` outside a run, so the panel only plots real measurements.
    """
    from tools.panel.state_model import _number, progress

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
    """Local folder holding a report: per-run folder, else the report dir."""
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


def summary_line(summary):
    """Format a compact p50 summary string across ``SUMMARY_KEYS``."""
    from tools.panel.state_model import fmt

    parts = []
    for key in SUMMARY_KEYS:
        stats = (summary or {}).get(key) or {}
        if stats.get("n"):
            parts.append(f"{key} p50 {fmt(stats.get('p50'), 1)}")
    return ", ".join(parts) or "-"


def report_rows(reports):
    """Format report metadata rows for the archived-runs list."""
    rows = []
    for report in reports or []:
        when = " ".join(part for part in (report.get("date"), report.get("time")) if part)
        rows.append(
            {
                "id": report.get("id") or "-",
                "when": when or "-",
                "name": report.get("name") or "-",
                "detail": summary_line(report.get("summary")),
            }
        )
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
    writer = csv.DictWriter(
        out, fieldnames=fields, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    for sample in (report or {}).get("samples", []):
        writer.writerow(sample)
    return out.getvalue()


def y_host(uri):
    """Host part of a dashboard URI, used as End Z's ``FYP_Y_IP``."""
    text = str(uri or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    host = text.split("/", 1)[0]
    if host.startswith("["):
        return host.split("]", 1)[0].lstrip("[")
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def z_env(base_env, uri):
    """Build subprocess environment variables for launching End Z."""
    env = dict(base_env or {})
    env["FYP_TEST"] = "1"
    env["FYP_Y_IP"] = y_host(uri) or "127.0.0.1"
    env.pop("SDL_VIDEODRIVER", None)  # Z is the only tier needing a display
    return env


def z_command(root, python=None):
    """Return argv to launch ``z_client.py`` using venv or specified Python."""
    root = Path(root)
    exe = Path(python) if python else root / "venv" / "Scripts" / "python.exe"
    return [str(exe), "-u", "z_client.py"]
