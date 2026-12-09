"""Markdown/CSV comparison rendering and top-level ``compare`` / ``write_outputs``."""
from __future__ import annotations

import csv
import io
from pathlib import Path

from common.compare.metrics import (
    FIELDS,
    add_deltas,
    aggregate,
    pick,
    summarise,
)
from common.compare.validity import (
    MIN_Z_FPS,
    _leg_rtt,
    _legs,
    annotate,
)


def _fmt(value, digits=1, suffix=""):
    if value is None or value == "":
        return "—"
    try:
        return f"{float(value):.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(value)


def _tier(x_value, y_value):
    parts = []
    if x_value is not None:
        parts.append(f"X {_fmt(x_value, 2)}")
    if y_value is not None:
        parts.append(f"Y {_fmt(y_value, 2)}")
    return " / ".join(parts) or "—"


def _cpu_cell(row):
    """``35 / 8 / 61`` = % of **one core** used by X / Y / Z, ``—`` when absent."""
    parts = []
    for key in ("cpu_x", "cpu_y", "cpu_z"):
        value = row.get(key)
        parts.append("—" if value is None else f"{float(value) * 100:.0f}")
    return " / ".join(parts)


def _delta_text(row):
    delta = row.get("e2e_p50_delta")
    pct = row.get("e2e_pct")
    if delta is None:
        return "—"
    return f"{delta:+.2f} ms" if pct is None else f"{delta:+.2f} ms ({pct:+.1f}%)"


def _verdict(row):
    return "ok" if row.get("valid") else f"✗ {row.get('invalid_reason') or 'invalid'}"


def aggregate_markdown(rows):
    """One line per configuration: n, median e2e, min–max, spread, verdict."""
    lines = [
        "| Pattern | Plan | n | e2e p50 (median) | min–max | spread | Δ vs baseline "
        "| e2e − n·rtt | p90 | ticks/s | CPU core % X/Y/Z | valid | reports |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        e2e = row.get("e2e_p50")
        rtt = row.get("rtt_p50")
        legs = _legs(row)
        leg_rtt = _leg_rtt(row, rtt)
        beyond = (
            round(float(e2e) - legs * float(leg_rtt), 2)
            if legs and e2e is not None and leg_rtt is not None
            else None
        )
        span = (
            f"{_fmt(row.get('e2e_min'), 2)}–{_fmt(row.get('e2e_max'), 2)}"
            if row.get("e2e_min") is not None
            else "—"
        )
        reports = row.get("reports") or [row.get("id")]
        runs = row.get("n") or 1
        valued = row.get("values_n")
        n_text = (
            str(runs)
            if valued is None or valued == runs
            else f"{runs} ({valued} valued)"
        )
        lines.append(
            f"| {row.get('placement')} | {row.get('plan') or '—'} "
            f"| {n_text} | {_fmt(e2e, 2, ' ms')} | {span} "
            f"| {_fmt(row.get('e2e_spread'), 1, ' %')} | {_delta_text(row)} "
            f"| {_fmt(beyond, 2, ' ms')} | {_fmt(row.get('e2e_p90'), 2, ' ms')} "
            f"| {_fmt(row.get('ticks_per_s'), 1)} | {_cpu_cell(row)} "
            f"| {_verdict(row)} "
            f"| {', '.join(str(name) for name in reports)} |"
        )
    return "\n".join(lines)


def markdown(rows):
    """Comparison table (latency, network share, pipeline tier, per-task, upload)."""
    if rows and rows[0].get("_aggregate"):
        return aggregate_markdown(rows)
    lines = [
        "| Pattern | Report | chain | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs baseline | p90 "
        "| X / Y / Z fps | ticks/s · back · timeouts | render p50 | encode p50 | upload "
        "| rtt_zy p50 | CPU core % X/Y/Z | valid |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        upload = (
            "—"
            if not row.get("offload_kb_s")
            else _fmt(row["offload_kb_s"], 1, " KB/s")
        )
        e2e = row.get("e2e_p50")
        rtt = row.get("rtt_p50")
        legs = _legs(row)
        leg_rtt = _leg_rtt(row, rtt)
        beyond = (
            round(float(e2e) - legs * float(leg_rtt), 2)
            if legs and e2e is not None and leg_rtt is not None
            else None
        )
        ticks = row.get("ticks_per_s")
        health = (
            f"{_fmt(ticks, 1)} · {_fmt(row.get('tick_backwards'), 0)}"
            f" · {_fmt(row.get('chain_timeouts'), 0)}"
            if ticks is not None
            else "—"
        )
        delta_text = _delta_text(row)
        verdict = _verdict(row)
        lines.append(
            f"| {row['placement']} | `{row['id']}` "
            f"| {row.get('chain') or '—'} "
            f"| {_fmt(rtt, 2, ' ms')} "
            f"| {_fmt(e2e, 2, ' ms')} | {_fmt(beyond, 2, ' ms')} | {delta_text} "
            f"| {_fmt(row.get('e2e_p90'), 2, ' ms')} "
            f"| {_fmt(row.get('x_fps'), 0)} / {_fmt(row.get('y_fps'), 0)} / "
            f"{_fmt(row.get('z_fps'), 0)} "
            f"| {health} "
            f"| {_tier(row.get('render_x'), row.get('render_y'))} "
            f"| {_tier(row.get('encode_x'), row.get('encode_y'))} "
            f"| {upload} "
            f"| {_fmt(row.get('rtt_zy_p50'), 2, ' ms')} "
            f"| {_cpu_cell(row)} "
            f"| {verdict} |"
        )
    return "\n".join(lines)


def csv_text(rows):
    """Render comparison rows as RFC-style CSV text."""
    out = io.StringIO()
    writer = csv.DictWriter(
        out,
        fieldnames=list(FIELDS) + ["e2e_p50_delta", "e2e_pct"],
        extrasaction="ignore",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


def compare(
    reports,
    baseline="all_cloud",
    placements=None,
    workload=None,
    min_z_fps=MIN_Z_FPS,
    aggregate_runs=False,
):
    """Rows with deltas and validity, ready for ``markdown()``/``csv_text()``."""
    if aggregate_runs:
        rows = []
        for report in reports:
            row = summarise(report) if "summary" in report else dict(report)
            if workload and row.get("workload") != workload:
                continue
            if placements and (row.get("placement") or "legacy") not in placements:
                continue
            rows.append(row)
        rows = aggregate(rows, min_z_fps=min_z_fps)
    else:
        rows = pick(reports, placements, workload)
    return annotate(add_deltas(rows, baseline=baseline), min_z_fps=min_z_fps)


def write_outputs(rows, markdown_path=None, csv_path=None):
    """Write Markdown and/or CSV comparison outputs to disk."""
    paths = {}
    if markdown_path:
        path = Path(markdown_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown(rows) + "\n", encoding="utf-8")
        paths["markdown"] = str(path)
    if csv_path:
        path = Path(csv_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(csv_text(rows), encoding="utf-8")
        paths["csv"] = str(path)
    return paths
