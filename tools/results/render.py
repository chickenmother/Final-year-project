"""Markdown table builders and generated-region splicing for results sheets."""
from __future__ import annotations

import json

from tools.results.collect import (
    collect,
    combinations,
    condition_of,
    dash,
    e2e_cell,
    is_local,
    load_of,
    local_host,
    median,
    placement_of,
    session_mark,
    video_of,
    wire_mbps,
    workload_of,
)
from tools.results.registry import (
    CONDITION_ORDER,
    EXTRA,
    KEPT,
    LATEST,
    LOCAL_DATASETS,
    ORDER,
    ROOT,
    SPIKE_TITLE,
    STATUS,
    VIDEO_ORDER,
    WORKLOAD_ORDER,
    _rank,
    designed_cells,
    row_sort_key,
)


def _grid_header():
    return [
        "| placement | video | workload | condition | n (runs) | e2e p50 (ms) "
        "| \u0394 vs real link (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) "
        "| CPU X/Y/Z (cores) | RAM X/Y/Z (MB) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]


def combination_lines(runs):
    """Table 1: the combination grid, grouped by latency condition."""
    measured = combinations(runs)
    designed = designed_cells()
    real = {}
    for cell, entries in measured.items():
        if cell[3] != "none (real link)":
            continue
        values = [e["row"]["e2e"] for e in entries if e["row"].get("e2e") is not None]
        if values:
            real[cell[:3]] = median(values)
    keys = set(measured) | designed
    conditions = [c for c in CONDITION_ORDER if any(k[3] == c for k in keys)]
    conditions += sorted({k[3] for k in keys} - set(CONDITION_ORDER))
    lines = []
    for condition in conditions:
        block = sorted((k for k in keys if k[3] == condition), key=row_sort_key)
        if not block:
            continue
        title = SPIKE_TITLE if condition.startswith("300 ms spike") else condition
        lines += [f"**Condition: {title}**", ""] + _grid_header()
        for key in block:
            placement, video, workload, cond = key
            entries = measured.get(key) or []
            if not entries:
                lines.append(
                    f"| {placement} | {video} | {workload} | {cond} | 0 "
                    "| — | — | — | — | — | — | — |"
                )
                continue
            rows = [e["row"] for e in entries]
            bad = "" if all(r["valid"] for r in rows) else " ✗"
            cpu = " / ".join(
                dash(median([r[f"cpu_{t}"] for r in rows]), 2)
                for t in ("x", "y", "z")
            )
            ram = " / ".join(
                dash(median([r.get(f"rss_{t}") for r in rows]), 0)
                for t in ("x", "y", "z")
            )
            base = real.get((placement, video, workload))
            here = median([r["e2e"] for r in rows if r.get("e2e") is not None])
            if cond == "none (real link)" or base is None or here is None:
                delta = "—"
            else:
                delta = f"{here - base:+.1f}"
            lines.append(
                f"| {placement}{session_mark(entries)} | {video} | {workload} | {cond} "
                f"| {len(rows)} | {e2e_cell(rows)} | {delta} "
                f"| {dash(median([r['p90'] for r in rows]))} "
                f"| {dash(median([r['z_fps'] for r in rows]))}{bad} "
                f"| {dash(median([wire_mbps(e['report'], r) for e, r in zip(entries, rows)]), 0)} "
                f"| {cpu} | {ram} |"
            )
        lines.append("")
    return lines


def baseline_lines(runs=None):
    """The floor: local play on one machine, no network, no codec."""
    if runs is None:
        runs = []
        for dataset in LOCAL_DATASETS:
            if (ROOT / "docs" / "reports" / dataset / "runs").is_dir():
                runs += collect(dataset)
    cells = {}
    for entry in runs:
        report = entry["report"]
        if not is_local(report):
            continue
        key = (local_host(report), video_of(report), workload_of(report))
        cells.setdefault(key, []).append(entry)
    if not cells:
        return []
    lines = [
        "| measured on | resolution / rate | workload | n (runs) | e2e p50 (ms) "
        "| p90 (ms) | fps (1/s) | render p50 (ms) | CPU Z (cores) | RAM Z (MB) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for key in sorted(
        cells,
        key=lambda k: (k[0], _rank(k[1], VIDEO_ORDER), _rank(k[2], WORKLOAD_ORDER)),
    ):
        entries = cells[key]
        rows = [e["row"] for e in entries]
        bad = "" if all(r["valid"] for r in rows) else " ✗"
        lines.append(
            f"| {key[0]} | {key[1]} | {key[2]} | {len(rows)} | {e2e_cell(rows)} "
            f"| {dash(median([r['p90'] for r in rows]))} "
            f"| {dash(median([r['z_fps'] for r in rows]))}{bad} "
            f"| {dash(median([r['render'] for r in rows]))} "
            f"| {dash(median([r['cpu_z'] for r in rows]), 2)} "
            f"| {dash(median([r.get('rss_z') for r in rows]), 0)} |"
        )
    lines.append("")
    return lines


def _stage(env, name, tier):
    return (((env.get("task_stats") or {}).get(name) or {}).get(tier) or {}).get("p50")


def _render_cost(report):
    """What the tier that renders pays per frame (render + encode, or render + present)."""
    summary = report.get("summary") or {}
    env = report.get("environment") or {}
    placement = placement_of(report)
    if placement == "client render":
        return ((summary.get("z_render") or {}).get("p50") or 0) + (
            (summary.get("present") or {}).get("p50") or 0
        )
    return (_stage(env, "render", "Y") or 0) + (_stage(env, "encode", "Y") or 0)


def curve_lines(runs):
    """Tables 2 and 3: the two load curves (demand on the renderer, capacity on Z)."""
    render_load, client_load = {}, {}
    for entry in runs:
        report = entry["report"]
        name = (report.get("plan") or {}).get("name") or ""
        load = load_of(report)
        if load <= 1:
            continue
        if (
            "client renderer" in name
            and int((report.get("environment") or {}).get("client_overdraw") or 1) > 1
        ):
            client_load.setdefault(load, []).append(entry)
        elif "render load" in name or "super stress" in name:
            render_load.setdefault((placement_of(report), load), []).append(entry)

    lines = [
        "**Render load — CPU rasterisation only: the renderer draws the same frame N "
        "times** (`render_overdraw`). This stresses the software renderer and nothing "
        "else; a GPU renderer would barely notice it, so the boundary below is a "
        "property of this implementation rather than of the placement.",
        "",
        "| raster passes (×) | client render: Z render + present (ms) "
        "| client render: Z fps (1/s) | All Edge: Y render + encode (ms) "
        "| All Edge: Z fps (1/s) |",
        "|---|---|---|---|---|",
    ]
    levels = sorted({load for (_p, load) in render_load})
    for level in levels:
        client = [
            e
            for (p, l), v in render_load.items()
            if l == level and p == "client render"
            for e in v
        ]
        edge = [
            e
            for (p, l), v in render_load.items()
            if l == level and p == "All Edge"
            for e in v
        ]
        lines.append(
            f"| ×{level} "
            f"| {dash(median([_render_cost(e['report']) for e in client])) if client else '—'} "
            f"| {dash(median([e['row']['z_fps'] for e in client])) if client else '—'} "
            f"| {dash(median([_render_cost(e['report']) for e in edge])) if edge else '—'} "
            f"| {dash(median([e['row']['z_fps'] for e in edge])) if edge else '—'} |"
        )
    lines.append("")

    lines += [
        "**Client load — only End Z's renderer is loaded** "
        "(`client_overdraw`, Y stays at ×1):",
        "",
        "| client raster passes (×) | Z render + present (ms) | Z CPU (cores) "
        "| Z fps (1/s) | client render e2e p50 (ms) |",
        "|---|---|---|---|---|",
    ]
    for level in sorted(client_load):
        entries = client_load[level]
        rows = [e["row"] for e in entries]
        lines.append(
            f"| ×{level} "
            f"| {dash(median([_render_cost(e['report']) for e in entries]))} "
            f"| {dash(median([r['cpu_z'] for r in rows]), 2)} "
            f"| {dash(median([r['z_fps'] for r in rows]))} "
            f"| {e2e_cell(rows)} |"
        )
    lines.append("")
    return lines


def exception_lines():
    """Table 4: the cells the current session cannot cover, and why."""
    lines = [
        "| raster passes (×) | All Edge: e2e p50 (ms) | All Edge: Z fps (1/s) "
        "| client render: e2e p50 (ms) | client render: Z fps (1/s) "
        "| Z decoder |",
        "|---|---|---|---|---|---|",
    ]
    hardware = collect("hardware_codec")
    for level in (16, 32, 64):
        cells = []
        for pattern in ("All Edge", "client render"):
            entries = [
                e
                for e in hardware
                if load_of(e["report"]) == level and placement_of(e["report"]) == pattern
            ]
            cells.append([e["row"] for e in entries])
        edge, client = cells
        decoders = set()
        for entry in hardware:
            if load_of(entry["report"]) == level:
                resources = (entry["report"].get("environment") or {}).get("resources") or {}
                decoders.add((resources.get("z") or {}).get("decoder") or "—")
        decoder = (
            decoders.pop()
            if len(decoders) == 1
            else "mixed: " + ", ".join(sorted(decoders))
        )
        lines.append(
            f"| ×{level} "
            f"| {dash(median([r['e2e'] for r in edge])) if edge else '—'} "
            f"| {dash(median([r['z_fps'] for r in edge])) if edge else '—'} "
            f"| {dash(median([r['e2e'] for r in client])) if client else '—'} "
            f"| {dash(median([r['z_fps'] for r in client])) if client else '—'} "
            f"| `{decoder}` |"
        )
    lines += [
        "",
        "| run | conditions | n (runs) | e2e p50 (ms) | Z fps (1/s) "
        "| why it is not a grid row |",
        "|---|---|---|---|---|---|",
    ]
    for entry in collect("legacy_fallback"):
        report = entry["report"]
        x_fps = ((report.get("summary") or {}).get("x_fps") or {}).get("p50")
        moved = "pipeline moved to Y" if (x_fps or 0) < 5 else "pipeline stayed on X"
        lines.append(
            f"| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, {moved} | 1 "
            f"| {dash(entry['row']['e2e'])} | {dash(entry['row']['z_fps'])} "
            "| the thresholds are environment settings, not a plan field |"
        )
    lines.append("")
    return lines


def _first_date(base):
    """Earliest report date in a dataset, for folders that predate manifests."""
    dates = []
    for path in (base / "runs").glob("*/*.json"):
        stem = path.stem
        if len(stem) >= 8 and stem[:8].isdigit():
            dates.append(f"{stem[:4]}-{stem[4:6]}-{stem[6:8]}")
    return min(dates) if dates else "—"


def catalogue_lines():
    """The history document's catalogue: what is current, what is kept."""
    lines = [
        "| dataset | measured | commit | runs | cells | verdict | status |",
        "|---|---|---|---|---|---|---|",
    ]
    for dataset in (LATEST,) + KEPT:
        base = ROOT / "docs" / "reports" / dataset
        if not base.is_dir():
            continue
        runs_dir = base / "runs"
        runs = len(list(runs_dir.glob("*/*.json"))) if runs_dir.is_dir() else 0
        started, commit, ok, bad = "—", None, 0, 0
        for manifest_path in sorted(base.glob("*manifest*.json")):
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if started == "—":
                started = str(manifest.get("started") or "—")[:10]
            commit = manifest.get("commit") or commit
            for cell in manifest.get("cells") or []:
                if cell.get("ok"):
                    ok += 1
                else:
                    bad += 1
        if started == "—":
            started = _first_date(base)
        cells = ok + bad
        verdict = (
            (f"{ok}/{cells} ok" + (f", {bad} failed" if bad else ""))
            if cells
            else "—"
        )
        status = (
            "current"
            if dataset == LATEST
            else STATUS.get(dataset, "kept (cannot be re-measured)")
        )
        lines.append(
            f"| `{dataset}/` | {started} | `{commit or 'see README'}` | {runs} "
            f"| {cells or '—'} | {verdict} | {status} |"
        )
    lines.append("")
    return lines


def region_markers(name):
    return (f"<!-- generated: begin {name} -->", f"<!-- generated: end {name} -->")


def read_region(text, name):
    begin, end = region_markers(name)
    if begin not in text or end not in text:
        return None
    return text.split(begin, 1)[1].split(end, 1)[0].strip()


def replace_region(text, name, block):
    begin, end = region_markers(name)
    if begin not in text or end not in text:
        raise SystemExit(f"{name}: marker pair missing from the document")
    head, rest = text.split(begin, 1)
    tail = rest.split(end, 1)[1]
    return f"{head}{begin}\n{block}\n\n{end}{tail}"


def build_regions():
    """Everything the two documents get from the runs."""
    runs = collect(LATEST) + [e for ds in EXTRA for e in collect(ds)]
    if not runs:
        raise SystemExit(f"no runs found in docs/reports/{LATEST}/runs")
    return {
        "baseline": "\n".join(baseline_lines()).strip(),
        "combinations": "\n".join(combination_lines(runs)).strip(),
        "curves": "\n".join(curve_lines(runs)).strip(),
        "exceptions": "\n".join(exception_lines()).strip(),
        "catalogue": "\n".join(catalogue_lines()).strip(),
    }


def full_sheets(runs):
    """The per-run evidence, written on request instead of living in the document."""
    lines = [
        f"# Per-run evidence — `{LATEST}`",
        "",
        "Generated by `tools/results_sheet.py --full`. Every row here is one run;",
        "the documents quote the medians.",
        "",
    ]
    for key in sorted(
        combinations(runs),
        key=lambda k: (ORDER.index(k[0]) if k[0] in ORDER else 99, k[1], k[2], k[3]),
    ):
        placement, video, workload, condition = key
        entries = (
            e
            for e in runs
            if (
                placement_of(e["report"]),
                video_of(e["report"]),
                workload_of(e["report"]),
                condition_of(e["report"]),
            )
            == key
        )
        lines += [
            f"## {placement} · {video} · {workload} · {condition}",
            "",
            "| report | date | e2e p50 (ms) | p90 (ms) | max (ms) | Z fps (1/s) "
            "| ticks/s (1/s) | CPU X/Y/Z (cores) | verdict |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for entry in entries:
            report, row = entry["report"], entry["row"]
            cpu = " / ".join(dash(row[f"cpu_{t}"], 2) for t in ("x", "y", "z"))
            verdict = "ok" if row["valid"] else "✗ " + row["reason"]
            lines.append(
                f"| `{entry['id']}` | {report.get('date', '—')} "
                f"| {dash(row['e2e'])} | {dash(row['p90'])} | {dash(row['max'])} "
                f"| {dash(row['z_fps'])} | {dash(row['ticks'])} | {cpu} | {verdict} |"
            )
        lines.append("")
    return "\n".join(lines)
