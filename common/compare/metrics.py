"""Report loading, row summarization, selection, deltas, and repeat aggregation."""
from __future__ import annotations

import json

from common import pipeline as P
from common.compare.validity import MIN_Z_FPS, validity

PLACEMENT_ORDER = {
    "legacy": 0,
    "all_cloud": 1,
    "offload_ab": 2,
    "all_edge": 3,
    "local": 4,
}
CHAIN_STAGES = ("A", "B", "C", "D", "E")
FIELDS = (
    "id", "placement", "placement_applied", "workload", "video_preset",
    "mode_final", "duration_s", "samples",
    "e2e_p50", "e2e_p90", "e2e_p99", "rtt_p50", "rtt_p90",
    "x_fps", "y_fps", "z_fps", "x_encode_p50", "x_encode_p95", "z_decode_p50",
    "sim_x", "sim_y", "hit_x", "hit_y", "render_x", "render_y", "render_z",
    "encode_x", "encode_y", "net_x", "net_z", "offload_kb_s", "offload_total",
    "chain", "ticks_per_s", "tick_backwards", "chain_timeouts", "crossings",
    "render_tier",
    "cpu_x", "cpu_y", "cpu_z", "rss_x", "rss_y", "rss_z", "present", "copy",
    "e2e_source", "e2e_ema_p50", "rtt_zy_p50", "stalls", "valid", "invalid_reason",
)
AGG_METRICS = (
    "e2e_p50", "e2e_p90", "e2e_p99", "rtt_p50", "rtt_zy_p50",
    "ticks_per_s", "offload_kb_s",
    "cpu_x", "cpu_y", "cpu_z", "rss_x", "rss_y", "rss_z",
    "present", "copy", "z_decode_p50", "z_fps",
)


def chain_label(tasks):
    """``A,B→X · C,D,E→Y`` for a placement table, ``—`` for a preset run."""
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
    """Load one JSON report file and verify it is a dict."""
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

    target_fps = None
    for source in (
        env.get("video_applied"),
        env.get("video_applied_y"),
        plan.get("x_video"),
        plan.get("y_video"),
        env.get("video_requested"),
    ):
        if isinstance(source, dict) and source.get("fps"):
            try:
                target_fps = float(source["fps"])
            except (TypeError, ValueError):
                continue
            break

    has_raw = bool((summary.get("e2e_raw") or {}).get("n"))
    e2e_key = "e2e_raw" if has_raw else "e2e"

    return {
        "id": report.get("id"),
        "plan": (plan.get("name") or "").strip(),
        "placement": env.get("placement") or plan.get("placement") or "legacy",
        "placement_applied": bool(env.get("placement_applied")),
        "workload": plan.get("workload"),
        "video_preset": plan.get("video_preset"),
        "target_fps": target_fps,
        "mode_final": env.get("mode_final"),
        "duration_s": report.get("duration_s"),
        "samples": len(report.get("samples") or []),
        "e2e_p50": metric(e2e_key) or None,
        "e2e_p90": metric(e2e_key, "p90") or None,
        "e2e_p99": metric(e2e_key, "p99") or None,
        "e2e_max": metric(e2e_key, "max") or None,
        "e2e_censored": env.get("e2e_censored"),
        "y_stream": env.get("y_stream") or {},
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
        "render_z": task("render", "Z"),
        "encode_x": task("encode", "X"),
        "encode_y": task("encode", "Y"),
        "net_x": task("net", "X"),
        "net_z": task("net", "Z"),
        "offload_kb_s": offload.get("kb_s"),
        "offload_total": offload.get("total"),
        "cpu_x": metric("cpu_x"),
        "cpu_y": metric("cpu_y"),
        "cpu_z": metric("cpu_z"),
        "rss_x": metric("rss_x"),
        "rss_y": metric("rss_y"),
        "rss_z": metric("rss_z"),
        "present": metric("present"),
        "copy": metric("copy"),
        "chain": chain_label(plan.get("placement_tasks")),
        "render_tier": env.get("render_tier"),
        "ticks_per_s": (
            env.get("ticks_per_s")
            if (env.get("ticks_per_s") or 0) >= 0
            else P.tick_stats(report.get("samples"))[0]
        ),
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
        current = chosen.get(placement)
        if current is None or str(row.get("id")) > str(current.get("id")):
            chosen[placement] = row
    return sorted(
        chosen.values(), key=lambda row: PLACEMENT_ORDER.get(row["placement"], 99)
    )


def add_deltas(rows, baseline="all_cloud"):
    """Add ``e2e_p50_delta`` / ``e2e_pct`` against the baseline row."""
    base = next((row for row in rows if row["placement"] == baseline), None)
    out = []
    for row in rows:
        row = dict(row)
        base_p50 = (base or {}).get("e2e_p50")
        if base_p50 and row.get("e2e_p50") is not None:
            row["e2e_p50_delta"] = round(row["e2e_p50"] - base_p50, 2)
            row["e2e_pct"] = (
                round((row["e2e_p50"] / base_p50 - 1) * 100, 1)
                if float(base_p50) >= 1.0
                else None
            )
        else:
            row["e2e_p50_delta"] = None
            row["e2e_pct"] = None
        out.append(row)
    return out


def _config_key(row):
    """Group repeats of the same configuration together."""
    return (row.get("plan") or "", row.get("placement") or "", row.get("chain") or "—")


def _median(values):
    """Median of the finite values, or ``None`` (compare stays dependency-free)."""
    data = sorted(float(value) for value in values if value is not None)
    if not data:
        return None
    middle = len(data) // 2
    if len(data) % 2:
        return round(data[middle], 2)
    return round((data[middle - 1] + data[middle]) / 2, 2)


def aggregate(rows, min_z_fps=MIN_Z_FPS):
    """Collapse repeats into one row per configuration (n/median/min/max)."""
    groups, order = {}, []
    for row in rows:
        key = _config_key(row)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    out = []
    for key in order:
        group = groups[key]
        base = dict(group[0])
        out.append(base)
        count = len(group)

        def numbers(metric):
            return [
                float(row[metric])
                for row in group
                if isinstance(row.get(metric), (int, float))
            ]

        e2e = numbers("e2e_p50")
        base["e2e_p50"] = _median(e2e) if e2e else None
        base["e2e_min"] = round(min(e2e), 2) if e2e else None
        base["e2e_max"] = round(max(e2e), 2) if e2e else None
        base["e2e_spread"] = (
            round((max(e2e) - min(e2e)) / _median(e2e) * 100, 1)
            if e2e and _median(e2e)
            else None
        )
        base["values_n"] = len(e2e)
        for metric in AGG_METRICS:
            if metric == "e2e_p50":
                continue
            values = numbers(metric)
            base[metric] = _median(values) if values else None

        base["n"] = count
        base["reports"] = [row.get("id") for row in group]
        base["id"] = base["reports"][0] + (f" +{count - 1}" if count > 1 else "")
        problems = set()
        for row in group:
            problems.update(validity(row, min_z_fps))
        problems.update(validity(base, min_z_fps))
        base["invalid_reason"] = "; ".join(sorted(problems))
        base["valid"] = not problems
        base["_aggregate"] = True

    out.sort(
        key=lambda row: (PLACEMENT_ORDER.get(row.get("placement"), 99), row.get("plan") or "")
    )
    return out
