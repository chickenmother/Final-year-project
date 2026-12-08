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

from common import pipeline as P   # tick rate: forward steps only (see tick_stats)

PLACEMENT_ORDER = {"legacy": 0, "all_cloud": 1, "offload_ab": 2, "all_edge": 3,
                   "local": 4}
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

    # The rate the stream was asked to run at. Without it a 30 Hz cell reads as a
    # broken 60 (see validity); older reports carry no video_applied at all.
    target_fps = None
    # An All Edge cell streams from Y, so its rate lives in video_applied_y / y_video;
    # an All Cloud cell's lives in video_applied / x_video. Take whichever the report
    # actually carries rather than assuming the cloud tier is the one encoding.
    for source in (env.get("video_applied"), env.get("video_applied_y"),
                   plan.get("x_video"), plan.get("y_video"),
                   env.get("video_requested")):
        if isinstance(source, dict) and source.get("fps"):
            try:
                target_fps = float(source["fps"])
            except (TypeError, ValueError):
                continue
            break

    # WS4.2: reports written after the raw-latency fix carry e2e_raw (true
    # per-frame latency); older ones only have the EMA that Z used to send.
    # Prefer raw, and record which was used so a mixed table cannot mislead.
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
        # A run whose client never presented a frame has hundreds of samples and
        # no latency in any of them. 0.0 ms would be a lie - no frame is presented
        # instantly - so every percentile is absent rather than zero.
        "e2e_p50": metric(e2e_key) or None,
        "e2e_p90": metric(e2e_key, "p90") or None,
        "e2e_p99": metric(e2e_key, "p99") or None,
        "e2e_max": metric(e2e_key, "max") or None,
        # Frames that arrived after their input aged out of Z history: they are
        # absent from every percentile above, so the latency here is a floor.
        "e2e_censored": env.get("e2e_censored"),
        # WS6: Y's view of the stream it sends to Z - drops mean the client queue
        # filled and the sender asked for a keyframe instead of queueing more.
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
        "render_z": task("render", "Z"),   # a local floor draws on the client

        "encode_x": task("encode", "X"),
        "encode_y": task("encode", "Y"),
        "net_x": task("net", "X"),
        "net_z": task("net", "Z"),
        "offload_kb_s": offload.get("kb_s"),
        "offload_total": offload.get("total"),
        # WS5 G: who pays. cpu_* are cores used (0.35 = 35 % of one core),
        # rss_* MB, present = Z's blit+flip ms. Read them per tier across
        # patterns; the three machines are not comparable with each other.
        "cpu_x": metric("cpu_x"), "cpu_y": metric("cpu_y"), "cpu_z": metric("cpu_z"),
        "rss_x": metric("rss_x"), "rss_y": metric("rss_y"), "rss_z": metric("rss_z"),
        "present": metric("present"), "copy": metric("copy"),
        # WS3.5/F3: a chain only exists in placement_tasks, and a chain's tick
        # rate is 1/(round trip), so both travel with the row.  The flow-control
        # counters live in environment (they are per run, not per sample).
        "chain": chain_label(plan.get("placement_tasks")),
        "render_tier": env.get("render_tier"),
        # Reports written before the forward-only fix can hold a negative rate
        # (a rollback made the net advance negative). Tick rates are >= 0, so
        # recompute from the samples rather than quote a number like -60.4.
        "ticks_per_s": (env.get("ticks_per_s") if (env.get("ticks_per_s") or 0) >= 0
                         else P.tick_stats(report.get("samples"))[0]),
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
# Metrics that carry the *median of the repeats* in an aggregated row.  The
# resource columns belong here for the same reason e2e does: a row that says
# "5 repeats, median" must not show one run's CPU (it showed the first run's,
# which read 93 % where the five runs were 93/85/85/84/83).
AGG_METRICS = ("e2e_p50", "e2e_p90", "e2e_p99", "rtt_p50", "rtt_zy_p50",
               "ticks_per_s", "offload_kb_s",
               "cpu_x", "cpu_y", "cpu_z", "rss_x", "rss_y", "rss_z",
               "present", "copy", "z_decode_p50", "z_fps")


def _config_key(row):
    """Group repeats of the same configuration together."""
    return (row.get("plan") or "", row.get("placement") or "",
            row.get("chain") or "—")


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
    """Collapse repeats into one row per configuration (n/median/min/max).

    Aggregates the **per-run p50s**, not pooled samples: pooling would hide the
    run-to-run variance that repeating is meant to expose.  ``e2e_p50`` becomes
    the median of the runs' p50s, with ``e2e_min``/``e2e_max``/``e2e_spread``
    beside it; the other metrics carry their median.

    A configuration is valid only if every repeat is valid **and** the aggregate
    passes the gates — a run with `rtt 0` cannot be averaged away.
    """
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
            return [float(row[metric]) for row in group
                    if isinstance(row.get(metric), (int, float))]

        e2e = numbers("e2e_p50")
        base["e2e_p50"] = _median(e2e) if e2e else None
        base["e2e_min"] = round(min(e2e), 2) if e2e else None
        base["e2e_max"] = round(max(e2e), 2) if e2e else None
        base["e2e_spread"] = (round((max(e2e) - min(e2e)) / _median(e2e) * 100, 1)
                              if e2e and _median(e2e) else None)
        # repeats without a value (an aborted run) must not look like repeats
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
        for row in group:                 # a bad repeat cannot be averaged away
            problems.update(validity(row, min_z_fps))
        problems.update(validity(base, min_z_fps))
        base["invalid_reason"] = "; ".join(sorted(problems))
        base["valid"] = not problems
        base["_aggregate"] = True

    out.sort(key=lambda row: (PLACEMENT_ORDER.get(row.get("placement"), 99),
                              row.get("plan") or ""))
    return out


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
    elif row.get("e2e_source") == "raw" and row.get("e2e_p50") is None:
        # the report carries raw latency and has none: the client never showed
        # a new frame (1080p60 streaming, where X encodes at 20 ms/frame)
        problems.append("e2e not measured")
    # The local floor has no network by definition, so rtt 0 is expected there.
    # Rows whose chain never crosses the WAN (edge-only, WAN-free) are equally
    # legitimately rtt-free: the gate is there to prove the link was exercised.
    # A row with no chain information is NOT exempt — it could be anything.
    # WS5: a client_render row is priced with the Z<->Y probe, not X<->Y, so the
    # gate checks whichever RTT that row's only leg actually uses.
    chain = str(row.get("chain") or "—")
    wan_free = chain != "—" and int(row.get("crossings") or 0) == 0
    leg_rtt = _leg_rtt(row, row.get("rtt_p50"))
    if not leg_rtt and row.get("placement") != "local" and not wan_free:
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
        target = row.get("target_fps")
        # A local 30 Hz cell ticks at 60 and draws 30 on purpose: the chain rule
        # ("the client's fps IS its tick rate") would fail it against 53 fps.
        declares_slower = (target is not None and ticks is not None
                           and float(target) < 0.95 * float(ticks))
        if ticks and not declares_slower:
            floor = 0.9 * float(ticks)
            if float(z_fps) < floor:
                problems.append(f"z_fps {float(z_fps):.1f} < {floor:.1f}"
                                f" (chain {float(ticks):.1f} tick/s)")
        else:
            # A cell is judged against the rate it asked for. At 60 Hz that stays
            # the historical 57 fps floor; a 30 Hz cell presenting 29.8 fps is
            # exactly right, and marking it invalid made the only 1080p30
            # measurements the testbed has (2026-12-07) unquotable.
            goal = float(row.get("target_fps") or 60.0)
            floor = float(min_z_fps) if goal >= 60.0 else round(0.9 * goal, 1)
            if float(z_fps) < floor:
                problems.append(f"z_fps {float(z_fps):.0f} < {floor:.0f}")
    return problems

def load_applied(report):
    """True unless the plan asked for a render load the tier did not apply.

    Two archive cells were measured before the knob reached the tier that renders
    (x32 on All Cloud before x_server handled the message; a client_render cell
    whose client silently unloaded). The plan says x32 and the tier drew once, so
    the row says nothing about that load and must not enter an average. This is a
    data-quality rule like the ones in `validity`, which is why it lives here.
    """
    env = report.get("environment") or {}
    want = max(int(env.get("render_overdraw") or 1),
               int(env.get("client_overdraw") or 1))
    if want <= 1:
        return True
    if (report.get("plan") or {}).get("placement") == "client_render":
        got = (((report.get("summary") or {}).get("z_render")) or {}).get("p50") or 0
    else:
        stats = (env.get("task_stats") or {}).get("render") or {}
        # A local floor renders on Z (tools/local_bench), so Z is a legitimate
        # answer to "did the renderer actually do the work".
        entry = stats.get("X") or stats.get("Y") or stats.get("Z") or {}
        got = (entry or {}).get("p50") or 0
    # One pass costs ~0.28 ms at 720p on these boxes, so a run that really draws
    # k times should spend most of k x 0.28 ms. A quarter of that is a generous
    # floor: a tier is never 4x faster than the estimate, but a tier that ignored
    # the message spends one pass, which is what this catches.
    return float(got) >= max(0.15, 0.08 * want)




def annotate(rows, min_z_fps=MIN_Z_FPS):
    """Add ``valid``/``invalid_reason``; keeps reasons an aggregate already found."""
    out = []
    for row in rows:
        row = dict(row)
        problems = set()
        prior = (row.get("invalid_reason") or "").strip()
        if prior:                     # aggregate() recorded a failing repeat
            problems.update(part.strip() for part in prior.split(";")
                            if part.strip())
        problems.update(validity(row, min_z_fps))
        row["invalid_reason"] = "; ".join(sorted(problems))
        row["valid"] = not problems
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


def _cpu_cell(row):
    """``35 / 8 / 61`` = % of **one core** used by X / Y / Z, ``—`` when absent.

    This is not machine load: divide by that tier's logical CPU count (recorded
    as ``logical_cpus`` in ``environment.resources``) to get the figure Task
    Manager shows. 0.69 cores on an 8-CPU laptop is ~9 % of the machine.
    """
    parts = []
    for key in ("cpu_x", "cpu_y", "cpu_z"):
        value = row.get(key)
        parts.append("—" if value is None else f"{float(value) * 100:.0f}")
    return " / ".join(parts)


def _legs(row):
    """Network legs the frame path pays: one per chain crossing, else 0/1."""
    if str(row.get("render_tier") or "").strip().upper() == "Z":
        # WS5 client_render: the render happens on the client, so the row always
        # pays exactly one hop (Y<->Z) - even though no *stage* crossing is
        # recorded (the placement is a preset, not a custom table).
        return 1
    if (row.get("chain") or "—") != "—":
        return int(row.get("crossings") or 0)
    return 1 if str(row.get("mode_final") or "").upper() == "X" else 0


def _leg_rtt(row, rtt=None):
    """RTT that prices one crossing for this row (WS5).

    A chain whose render runs on End Z (``client_render``: D on Z) crosses
    Y<->Z, not X<->Y, so its leg is priced with the Z<->Y probe.  Everything
    else keeps using the X<->Y RTT the row already carries.

    ``render_tier`` comes straight from the report; older reports only have the
    chain label (``A,B,C→Y · D,E→Z``), so the label is the fallback.
    """
    tier = str(row.get("render_tier") or "").strip().upper()
    if not tier:
        label = str(row.get("chain") or "")
        tier = "Z" if "→Z" in label else ""
    if tier == "Z":
        return row.get("rtt_zy_p50")
    return rtt if rtt is not None else row.get("rtt_p50")


def _delta_text(row):
    delta = row.get("e2e_p50_delta")
    pct = row.get("e2e_pct")
    if delta is None:
        return "—"
    return f"{delta:+.2f} ms" if pct is None else f"{delta:+.2f} ms ({pct:+.1f}%)"


def _verdict(row):
    return ("ok" if row.get("valid")
            else f"✗ {row.get('invalid_reason') or 'invalid'}")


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
        beyond = (round(float(e2e) - legs * float(leg_rtt), 2)
                  if legs and e2e is not None and leg_rtt is not None else None)
        span = (f"{_fmt(row.get('e2e_min'), 2)}–{_fmt(row.get('e2e_max'), 2)}"
                if row.get("e2e_min") is not None else "—")
        reports = row.get("reports") or [row.get("id")]
        runs = row.get("n") or 1
        valued = row.get("values_n")
        n_text = str(runs) if valued is None or valued == runs \
            else f"{runs} ({valued} valued)"
        lines.append(
            f"| {row.get('placement')} | {row.get('plan') or '—'} "
            f"| {n_text} | {_fmt(e2e, 2, ' ms')} | {span} "
            f"| {_fmt(row.get('e2e_spread'), 1, ' %')} | {_delta_text(row)} "
            f"| {_fmt(beyond, 2, ' ms')} | {_fmt(row.get('e2e_p90'), 2, ' ms')} "
            f"| {_fmt(row.get('ticks_per_s'), 1)} | {_cpu_cell(row)} "
            f"| {_verdict(row)} "
            f"| {', '.join(str(name) for name in reports)} |")
    return "\n".join(lines)


def markdown(rows):
    """Comparison table (latency, network share, pipeline tier, per-task, upload).

    ``e2e − n·rtt`` is the part of the latency the pipeline owns, where ``n`` is
    the network legs the frame path actually pays: one per chain crossing (the
    report counts them) or one for a preset that streams from X.  All Edge and a
    0-crossing chain pay none, so the column stays blank instead of going
    negative.  With RTT ≈ 0 — every local run before the probe fix — it equals
    e2e, so only WAN rows are worth reading this way.

    Aggregated rows (``aggregate()``) switch to the per-configuration layout.
    """
    if rows and rows[0].get("_aggregate"):
        return aggregate_markdown(rows)
    lines = [
        "| Pattern | Report | chain | rtt p50 | e2e p50 | e2e − n·rtt | Δ vs baseline | p90 "
        "| X / Y / Z fps | ticks/s · back · timeouts | render p50 | encode p50 | upload "
        "| rtt_zy p50 | CPU core % X/Y/Z | valid |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        upload = ("—" if not row.get("offload_kb_s")
                  else _fmt(row["offload_kb_s"], 1, " KB/s"))
        e2e = row.get("e2e_p50")
        rtt = row.get("rtt_p50")
        legs = _legs(row)
        leg_rtt = _leg_rtt(row, rtt)
        beyond = (round(float(e2e) - legs * float(leg_rtt), 2)
                  if legs and e2e is not None and leg_rtt is not None else None)
        # Chain health in one cell: tick rate, backwards steps, gate expiries.
        ticks = row.get("ticks_per_s")
        health = (f"{_fmt(ticks, 1)} · {_fmt(row.get('tick_backwards'), 0)}"
                  f" · {_fmt(row.get('chain_timeouts'), 0)}"
                  if ticks is not None else "—")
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
            min_z_fps=MIN_Z_FPS, aggregate_runs=False):
    """Rows with deltas and validity, ready for markdown()/csv_text().

    ``aggregate_runs`` collapses repeats into one row per configuration
    (n/median/min/max) before the deltas, so the Δ is a difference of medians.
    It deliberately bypasses ``pick()``, which keeps only the newest report per
    placement — the repeats are the data here.
    """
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
