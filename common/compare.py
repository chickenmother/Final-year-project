"""WS4.2: compare test reports across placement patterns.

The research question is "where should each task run?", so the comparison has
to line up the same workload/video preset under All Cloud, Offload A/B and All
Edge and show latency, per-task compute and the upload cost side by side.

Kept free of sockets/pygame so it is unit-testable and can run anywhere the
reports are copied to.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

PLACEMENT_ORDER = {"legacy": 0, "all_cloud": 1, "offload_ab": 2, "all_edge": 3,
                   "local": 4}
CHAIN_STAGES = ("A", "B", "C", "D", "E")
FIELDS = (
    "id", "placement", "placement_applied", "workload", "video_preset",
    "mode_final", "duration_s", "samples",
    "e2e_p50", "e2e_p90", "e2e_p99", "rtt_p50", "rtt_p90",
    "x_fps", "y_fps", "z_fps", "x_encode_p50", "x_encode_p95", "z_decode_p50",
    "sim_x", "sim_y", "hit_x", "hit_y", "render_x", "render_y",
    "encode_x", "encode_y", "net_x", "net_z", "offload_kb_s", "offload_total",
    "chain", "ticks_per_s", "tick_backwards", "chain_timeouts", "crossings",
    "e2e_source", "e2e_ema_p50", "rtt_zy_p50", "stalls", "valid", "invalid_reason",
)


def chain_label(tasks):
    """``A,B→X · C,D,E→Y`` for a placement table, ``—`` for a preset run.

    Every custom row is literally ``placement: custom`` in the report, so the
    table needs its own label or four chains are indistinguishable in a
    comparison.  Consecutive stages on one tier are grouped.
    """
    if not tasks:
        return "—"
    groups = []
    for stage in CHAIN_STAGES:
        tier = str(tasks.get(stage) or "").strip().upper()
        if not tier:
            continue
        if groups and groups[-1][1] == tier:
            groups[-1][0].append(stage)
        else:
            groups.append(([stage], tier))
    return " · ".join(f"{','.join(stages)}→{tier}" for stages, tier in groups)



def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        report = json.load(handle)
    if not isinstance(report, dict):
        raise ValueError(f"{path} is not a report object")
    return report


def summarise(report):
    """Flatten one report into the columns the comparison needs."""
    env = report.get("environment") or {}
    plan = report.get("plan") or {}
    summary = report.get("summary") or {}
    tasks = env.get("task_stats") or {}
    offload = env.get("offload") or {}
    channels = env.get("channels") or {}

    def metric(key, field="p50"):
        return (summary.get(key) or {}).get(field)

    def task(name, tier):
        return (((tasks.get(name) or {}).get(tier)) or {}).get("p50")

    # WS4.2: reports written after the raw-latency fix carry e2e_raw (true
    # per-frame latency); older ones only have the EMA that Z used to send.
    # Prefer raw, and record which was used so a mixed table cannot mislead.
    has_raw = bool((summary.get("e2e_raw") or {}).get("n"))
    e2e_key = "e2e_raw" if has_raw else "e2e"

    return {
        "id": report.get("id"),
        "placement": env.get("placement") or plan.get("placement") or "legacy",
        "placement_applied": bool(env.get("placement_applied")),
        "workload": plan.get("workload"),
        "video_preset": plan.get("video_preset"),
        "mode_final": env.get("mode_final"),
        "duration_s": report.get("duration_s"),
        "samples": len(report.get("samples") or []),
        "e2e_p50": metric(e2e_key),
        "e2e_p90": metric(e2e_key, "p90"),
        "e2e_p99": metric(e2e_key, "p99"),
        "e2e_source": "raw" if has_raw else "ema",
        "e2e_ema_p50": metric("e2e") if has_raw else None,
        "rtt_p50": metric("rtt"),
        "rtt_p90": metric("rtt", "p90"),
        "rtt_zy_p50": metric("rtt_zy"),
        "stalls": channels.get("stalls"),
        "x_fps": metric("x_fps"),
        "y_fps": metric("y_fps"),
        "z_fps": metric("z_fps"),
        "x_encode_p50": metric("x_encode"),
        "x_encode_p95": metric("x_encode_p95"),
        "z_decode_p50": metric("z_decode"),
        "sim_x": task("sim", "X"),
        "sim_y": task("sim", "Y"),
        "hit_x": task("hit", "X"),
        "hit_y": task("hit", "Y"),
        "render_x": task("render", "X"),
        "render_y": task("render", "Y"),
        "encode_x": task("encode", "X"),
        "encode_y": task("encode", "Y"),
        "net_x": task("net", "X"),
        "net_z": task("net", "Z"),
        "offload_kb_s": offload.get("kb_s"),
        "offload_total": offload.get("total"),
        # WS3.5/F3: a chain only exists in placement_tasks, and a chain's tick
        # rate is 1/(round trip), so both travel with the row.  The flow-control
        # counters live in environment (they are per run, not per sample).
        "chain": chain_label(plan.get("placement_tasks")),
        "ticks_per_s": env.get("ticks_per_s"),
        "tick_backwards": env.get("tick_backwards"),
        "chain_timeouts": env.get("chain_timeouts"),
        "crossings": env.get("crossings"),
    }


def pick(reports, placements=None, workload=None):
    """One report per placement (the newest), optionally filtered by workload."""
    chosen = {}
    for report in reports:
        row = summarise(report) if "summary" in report else dict(report)
        if workload and row.get("workload") != workload:
            continue
        placement = row.get("placement") or "legacy"
        if placements and placement not in placements:
            continue
        # report ids are timestamps, so the larger id is the newer run
        current = chosen.get(placement)
        if current is None or str(row.get("id")) > str(current.get("id")):
            chosen[placement] = row
    return sorted(chosen.values(),
                  key=lambda row: PLACEMENT_ORDER.get(row["placement"], 99))


def add_deltas(rows, baseline="all_cloud"):
    """Add ``e2e_p50_delta`` / ``e2e_pct`` against the baseline row."""
    base = next((row for row in rows if row["placement"] == baseline), None)
    out = []
    for row in rows:
        row = dict(row)
        base_p50 = (base or {}).get("e2e_p50")
        if base_p50 and row.get("e2e_p50") is not None:
            row["e2e_p50_delta"] = round(row["e2e_p50"] - base_p50, 2)
            # A percentage against a sub-millisecond floor is noise (+19910%);
            # absolute milliseconds are the meaningful statement there.
            row["e2e_pct"] = (round((row["e2e_p50"] / base_p50 - 1) * 100, 1)
                              if float(base_p50) >= 1.0 else None)
        else:
            row["e2e_p50_delta"] = None
            row["e2e_pct"] = None
        out.append(row)
    return out


MIN_Z_FPS = 57.0        # below this the client, not the placement, is the limit


def validity(row, min_z_fps=MIN_Z_FPS):
    """Reasons a row cannot be quoted as data; an empty list means usable.

    Deliberately about *measurement* validity, not about interesting results:
    a slow chain, a pixel split with gate timeouts or an EMA-era report are
    still reported (with their columns), they are just not silently averaged
    into a conclusion.
    """
    problems = []
    if not row.get("samples"):
        problems.append("no samples")
    # The local floor has no network by definition, so rtt 0 is expected there.
    if not row.get("rtt_p50") and row.get("placement") != "local":
        problems.append("rtt 0")
    backwards = int(row.get("tick_backwards") or 0)
    if backwards:
        problems.append(f"{backwards} backwards")
    stalls = int(row.get("stalls") or 0)
    if stalls:
        problems.append(f"{stalls} stalls")
    z_fps = row.get("z_fps")
    if z_fps is not None:
        # A preset must reach the client's capacity floor. A chain is
        # flow-controlled to 1/(round trip), so its client fps IS its tick rate:
        # judge it against that (with 10% slack), never against 57.
        ticks = row.get("ticks_per_s")
        if ticks:
            floor = 0.9 * float(ticks)
            if float(z_fps) < floor:
                problems.append(f"z_fps {float(z_fps):.1f} < {floor:.1f}"
                                f" (chain {float(ticks):.1f} tick/s)")
        elif float(z_fps) < float(min_z_fps):
            problems.append(f"z_fps {float(z_fps):.0f} < {float(min_z_fps):.0f}")
    return problems


def annotate(rows, min_z_fps=MIN_Z_FPS):
    """Add ``valid``/``invalid_reason`` to every row."""
    out = []
    for row in rows:
        row = dict(row)
        problems = validity(row, min_z_fps)
        row["valid"] = not problems
        row["invalid_reason"] = "; ".join(problems)
        out.append(row)
    return out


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


def markdown(rows):
    """Comparison table (latency, network share, pipeline tier, per-task, upload).

    ``e2e − n·rtt`` is the part of the latency the pipeline owns, where ``n`` is
    the network legs the frame path actually pays: one per chain crossing (the
    report counts them) or one for a preset that streams from X.  All Edge and a
    0-crossing chain pay none, so the column stays blank instead of going
    negative.  With RTT ≈ 0 — every local run before the probe fix — it equals
    e2e, so only WAN rows are worth reading this way.
    """
    lines = [
        "| Pattern | Report | chain | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs baseline | p90 "
        "| X / Y / Z fps | ticks/s · back · timeouts | render p50 | encode p50 | upload "
        "| rtt_zy p50 | valid |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        delta = row.get("e2e_p50_delta")
        pct = row.get("e2e_pct")
        delta_text = ("—" if delta is None
                      else (f"{delta:+.2f} ms" if pct is None
                            else f"{delta:+.2f} ms ({pct:+.1f}%)"))
        upload = ("—" if not row.get("offload_kb_s")
                  else _fmt(row["offload_kb_s"], 1, " KB/s"))
        e2e = row.get("e2e_p50")
        rtt = row.get("rtt_p50")
        # Latency the pipeline owns = e2e minus the network legs it actually
        # pays.  A chain pays one leg per crossing (the report counts them); a
        # preset is not counted, so X-streaming rows pay one and All Edge none.
        is_chain = (row.get("chain") or "—") != "—"
        if is_chain:
            legs = int(row.get("crossings") or 0)
        else:
            legs = 1 if str(row.get("mode_final") or "").upper() == "X" else 0
        beyond = (round(float(e2e) - legs * float(rtt), 2)
                  if legs and e2e is not None and rtt is not None else None)
        # Chain health in one cell: tick rate, backwards steps, gate expiries.
        ticks = row.get("ticks_per_s")
        health = (f"{_fmt(ticks, 1)} · {_fmt(row.get('tick_backwards'), 0)}"
                  f" · {_fmt(row.get('chain_timeouts'), 0)}"
                  if ticks is not None else "—")
        verdict = ("ok" if row.get("valid")
                   else f"✗ {row.get('invalid_reason') or 'invalid'}")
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
            f"| {verdict} |")
    return "\n".join(lines)


def csv_text(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(FIELDS) + ["e2e_p50_delta",
                                                           "e2e_pct"],
                            extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


def compare(reports, baseline="all_cloud", placements=None, workload=None,
            min_z_fps=MIN_Z_FPS):
    """Rows with deltas and validity, ready for markdown()/csv_text()."""
    return annotate(add_deltas(pick(reports, placements, workload), baseline=baseline),
                    min_z_fps=min_z_fps)


def write_outputs(rows, markdown_path=None, csv_path=None):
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
