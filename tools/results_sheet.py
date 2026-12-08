"""Generate the tables of docs/tests_result.md and docs/test_history.md.

The prose in both documents is hand-written; every table between a pair of
``<!-- generated: ... -->`` markers is produced here, so a number cannot drift
from the run it claims to quote.

  python tools/results_sheet.py --check    # fail if either document is out of date
  python tools/results_sheet.py --write    # refresh both
  python tools/results_sheet.py --full     # also write the per-run sheets

Only one dataset is current (``LATEST``): the newest session, the one the report
quotes. Three more keep their runs in the repository because they cannot be
re-measured on a software-codec build. Everything older is a record - its runs
live outside the repository - so it is listed in the history document as text and
not read here.
"""
import argparse
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp          # noqa: E402
import common.report as report_mod    # noqa: E402

DOC = ROOT / "docs" / "tests_result.md"
HISTORY = ROOT / "docs" / "test_history.md"

# A median this close to the client's 10 s input window can be a floor;
# below it the censored frames cannot have shaped the median.
CENSOR_SHADOW_MS = 5000.0

LATEST = "session_20261206"

# Local floors are read by the baseline block, not by the grid: a local run has
# no placement and no injected condition, so it cannot be a combination row.
LOCAL_DATASETS = ("local_floor", "local_floor_on_z")
# A second session whose rows belong in the same table (the real-link condition, measured
# after the main session). Marked in the table so a reader can see which build produced
# them; the protocol is identical.
EXTRA = ("condition_cross_20261207", "resolution_switch", "tier2_1080p60_capacity",
         "probe_1080p_capacity", "tier0_1080p30_baseline", "tier3_real_link",
         "tier4_spikes")
KEPT = ("recheck_20261205", "hardware_codec", "legacy_fallback", "local_floor",
        "local_floor_on_z",
        "hardware_1080p", "censoring_check", "x_nvenc", "native_render",
        "condition_cross_20261207", "resolution_switch", "tier2_1080p60_capacity",
        "probe_1080p_capacity", "tier0_1080p30_baseline", "tier3_real_link",
        "tier4_spikes")
# Why a dataset is kept, when "cannot be re-measured" would be wrong.
STATUS = {"hardware_1080p": "kept (encoder A/B, one build)",
          "condition_cross_20261207": "kept (real-link condition, 13 runs)",
          "resolution_switch": "kept (window-fix verification, 4 runs)",
          "tier2_1080p60_capacity": "kept (tier 2, 1080p60 at capacity, 30 runs)",
          "probe_1080p_capacity": "kept (1080p30 control + send-wait probes, 4 runs)",
          "tier0_1080p30_baseline": "kept (tier 0, 1080p30 100 ms baseline, 12 runs)",
          "tier3_real_link": "kept (tier 3, real-link grid with drain-isolated reruns, 66 runs)",
          "tier4_spikes": "kept (tier 4, 300 ms spike grid with drain-isolated reruns, 60 runs)",
          "local_floor_on_z": "kept (the local floor on End Z, 27 runs)",
          "censoring_check": "kept (fix confirmation, 3 runs)",
          "x_nvenc": "kept (cloud-GPU arm, 3 runs)",
          "native_render": "kept (render-size A/B, 3 runs)",
          "recheck_20261205": "superseded (previous session)"}

PLACEMENTS = {
    "all_cloud": "All Cloud",
    "offload_ab": "Offload A/B",
    "custom": "Offload D/E",
    "all_edge": "All Edge",
    "client_render": "client render",
    "legacy": "legacy auto",
}
ORDER = ["All Cloud", "Offload A/B", "Offload D/E", "All Edge", "client render", "legacy auto"]
# The axes in the order the document reads them: condition first (nothing
# injected, the baseline injection, then the transient), then resolution/rate,
# then load. Placement keeps ORDER above.
CONDITION_ORDER = ["none (real link)", "100 ms injected",
                   "300 ms spike (5 s @ t=25 s)"]
VIDEO_ORDER = ["1280x720 @ 60 Hz", "1920x1080 @ 30 Hz", "1920x1080 @ 60 Hz"]
WORKLOAD_ORDER = ["medium", "heavy", "stress (raster ×32)"]
SPIKE_TITLE = "300 ms spike on the X↔Y leg (5 s at t=25 s)"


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
    if " on " in name:                       # "local floor on <host> (...)"
        return name.split(" on ", 1)[1].split(" (", 1)[0].strip()
    return "—"                          # a report from before the host was named


def _rank(value, order):
    return order.index(value) if value in order else len(order)


def row_sort_key(cell):
    """Placement, then resolution/rate, then load - the document's reading order."""
    placement, video, workload, _condition = cell
    return (_rank(placement, ORDER), _rank(video, VIDEO_ORDER),
            _rank(workload, WORKLOAD_ORDER))


def designed_cells():
    """The cells the design requires, so an unrun cell still gets a row.

    Imported lazily: coverage imports this module for the cell definition, so a
    module-level import would be circular.
    """
    try:
        from tools import coverage
        cells, _waived = coverage.expand(coverage.load_design())
        return cells
    except Exception:                      # a broken design must not kill the doc
        return set()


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
    events = [e for e in ((report.get("plan") or {}).get("events") or [])
              if e.get("kind") == "delay"]
    if not events:
        return "none (real link)"
    spikes = [e for e in events if e.get("hold_s")]
    if spikes:
        e = spikes[0]
        return (f"{int(e.get('delay_ms') or 0)} ms spike "
                f"({float(e['hold_s']):g} s @ t={float(e.get('at_s') or 0):g} s)")
    base = max(int(e.get("delay_ms") or 0) for e in events)
    return f"{base} ms injected"


def load_of(report):
    env = report.get("environment") or {}
    return max(int(env.get("render_overdraw") or 1),
               int(env.get("client_overdraw") or 1))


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
        "render": flat.get("render_z"),      # a local floor renders on Z
        "cpu_x": (summary.get("cpu_x") or {}).get("p50"),
        "cpu_y": (summary.get("cpu_y") or {}).get("p50"),
        "cpu_z": (summary.get("cpu_z") or {}).get("p50"),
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
            continue                       # the declared render load was not applied
        runs.append({"id": report.get("id") or path.stem, "report": report,
                     "row": run_row(report), "dataset": dataset})
    return runs


def combinations(runs):
    """One row per combination: placement x video x workload x condition.

    Only the ×32 raster level counts as the ``stress`` value; the other levels
    (×2 … ×64) are points on the load curves, not combinations of their own.
    """
    cells = {}
    for entry in runs:
        report = entry["report"]
        if is_local(report):        # the floor has its own table, not a placement row
            continue
        load = load_of(report)
        if load not in (1, 32):
            continue
        key = (placement_of(report), video_of(report), workload_of(report),
               condition_of(report))
        cells.setdefault(key, []).append(entry)
    return cells


def wire_mbps(report, row):
    """kbit/s on the link the pattern actually pays for - derived, not configured.

    Which leg that is depends on the placement, so the figure is only comparable
    between rows that cross the same link:

    * All Cloud / Offload A/B - the **WAN**, ``frame_kb.x``, the stream X produces;
    * All Edge - the **LAN to the viewer**, ``frame_kb.y``;
    * client render - **state down** to Z, ~9 KB per tick;
    * Offload C - **state up** to Y, a few tens of bytes per tick (the render moved,
      so nothing large crosses).
  
    Bytes are what arrived, not what the plan asked for: the video preset is a
    cap, and the encoder may sit well under it.
    """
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
        rate = row.get("ticks") or fps      # a chain's state rate is its tick rate
        if not rate or rate <= 0:
            return None                     # a rollback must not print a negative rate
        return per_message * 8 * rate / 1e3
    if frames.get("y"):
        if not fps or fps <= 0:
            return None
        return frames["y"] * 8192 * fps / 1e6
    return None


def e2e_cell(rows):
    """The cell's e2e, prefixed with a floor sign when the median may be a floor.

    A censored frame is one whose input had aged out of the client's history, so it has
    no latency sample at all. That matters when the cell's latency is *near* the window
    - the tail is cut and the median is the edge of the ruler. It does not matter on a
    48 ms cell where a handful of frames were untimed at the start of the run, and
    marking those would cry wolf.
    """
    values = [r["e2e"] for r in rows if r["e2e"] is not None]
    value = dash(median(values)) if values else "—"
    censored = sum((r.get("censored") or 0) for r in rows)
    if value != "—" and censored and values:
        if median(values) >= CENSOR_SHADOW_MS:
            return "≥" + value
    return value


def session_mark(entries):
    """" †" when the cell was measured by an extra session rather than the main one."""
    return " †" if any(e.get("dataset") in EXTRA for e in entries) else ""


def _grid_header():
    return ["| placement | video | workload | condition | n (runs) | e2e p50 (ms) "
            "| \u0394 vs real link (ms) | p90 (ms) | Z fps (1/s) | wire (kbit/s) "
            "| CPU X/Y/Z (cores) | status |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]


def combination_lines(runs):
    """Table 1: the combination grid, grouped by latency condition.

    Rows are the **designed** cells plus anything measured that the design does
    not require, so a cell that has not run yet still appears (``0`` and ``—``)
    instead of quietly vanishing, and a measured cell that is not designed is
    kept and marked ``extra`` instead of being lost. Order: condition (nothing
    injected -> the baseline injection -> the transient), then placement, then
    resolution/rate (720p60, 1080p30, 1080p60), then load (medium, heavy,
    stress) - the order the document reads them in.
    """
    measured = combinations(runs)
    designed = designed_cells()
    # The no-injection twin of each cell, so the injection can be quoted as a
    # delta instead of an absolute: where the path has capacity it should be
    # ~the injected 100 ms, and where it does not the queue swamps it.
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
                lines.append(f"| {placement} | {video} | {workload} | {cond} | 0 "
                             f"| — | — | — | — | — | — "
                             f"| not measured |")
                continue
            rows = [e["row"] for e in entries]
            bad = "" if all(r["valid"] for r in rows) else " ✗"
            cpu = " / ".join(dash(median([r[f"cpu_{t}"] for r in rows]), 2)
                             for t in ("x", "y", "z"))
            status = "measured" if key in designed else "extra"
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
                f"| {cpu} | {status} |")
        lines.append("")
    return lines


def baseline_lines(runs=None):
    """The floor: local play on one machine, no network, no codec.

    Every remote row is read against this one ("All Edge costs +X ms over local
    play"), so it sits above the grid rather than inside it: a local run has no
    placement and no injected condition. ``fps`` is presented frames, which is
    what that column means everywhere else; a local run cannot ask for a 30 Hz
    *stream*, only for a 30 Hz draw (simulation stays at 60).
    """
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
    lines = ["| measured on | resolution / rate | workload | n (runs) | e2e p50 (ms) "
             "| p90 (ms) | fps (1/s) | render p50 (ms) | CPU Z (cores) | status |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for key in sorted(cells, key=lambda k: (k[0], _rank(k[1], VIDEO_ORDER),
                                            _rank(k[2], WORKLOAD_ORDER))):
        entries = cells[key]
        rows = [e["row"] for e in entries]
        bad = "" if all(r["valid"] for r in rows) else " ✗"
        lines.append(
            f"| {key[0]} | {key[1]} | {key[2]} | {len(rows)} | {e2e_cell(rows)} "
            f"| {dash(median([r['p90'] for r in rows]))} "
            f"| {dash(median([r['z_fps'] for r in rows]))}{bad} "
            f"| {dash(median([r['render'] for r in rows]))} "
            f"| {dash(median([r['cpu_z'] for r in rows]), 2)} | measured |")
    lines.append("")
    return lines


def _stage(env, name, tier):
    return ((((env.get("task_stats") or {}).get(name) or {}).get(tier) or {})
            .get("p50"))


def _render_cost(report):
    """What the tier that renders pays per frame (render + encode, or render + present)."""
    summary = report.get("summary") or {}
    env = report.get("environment") or {}
    placement = placement_of(report)
    if placement == "client render":
        return ((summary.get("z_render") or {}).get("p50") or 0) + \
               ((summary.get("present") or {}).get("p50") or 0)
    return (_stage(env, "render", "Y") or 0) + (_stage(env, "encode", "Y") or 0)


def curve_lines(runs):
    """Tables 2 and 3: the two load curves (demand on the renderer, capacity on Z)."""
    render_load, client_load = {}, {}
    for entry in runs:
        report = entry["report"]
        name = ((report.get("plan") or {}).get("name") or "")
        load = load_of(report)
        if load <= 1:
            continue
        if "client renderer" in name and int((report.get("environment") or {})
                                             .get("client_overdraw") or 1) > 1:
            client_load.setdefault(load, []).append(entry)
        elif "render load" in name or "super stress" in name:
            render_load.setdefault((placement_of(report), load), []).append(entry)

    lines = ["**Render load — CPU rasterisation only: the renderer draws the same frame N "
             "times** (`render_overdraw`). This stresses the software renderer and nothing "
             "else; a GPU renderer would barely notice it, so the boundary below is a "
             "property of this implementation rather than of the placement.", "",
             "| raster passes (×) | client render: Z render + present (ms) "
             "| client render: Z fps (1/s) | All Edge: Y render + encode (ms) "
             "| All Edge: Z fps (1/s) |",
             "|---|---|---|---|---|"]
    levels = sorted({load for (_p, load) in render_load})
    for level in levels:
        client = [e for (p, l), v in render_load.items() if l == level and p == "client render"
                  for e in v]
        edge = [e for (p, l), v in render_load.items() if l == level and p == "All Edge"
                for e in v]
        lines.append(
            f"| ×{level} "
            f"| {dash(median([_render_cost(e['report']) for e in client])) if client else '—'} "
            f"| {dash(median([e['row']['z_fps'] for e in client])) if client else '—'} "
            f"| {dash(median([_render_cost(e['report']) for e in edge])) if edge else '—'} "
            f"| {dash(median([e['row']['z_fps'] for e in edge])) if edge else '—'} |")
    lines.append("")

    lines += ["**Client load — only End Z's renderer is loaded** "
              "(`client_overdraw`, Y stays at ×1):", "",
              "| client raster passes (×) | Z render + present (ms) | Z CPU (cores) "
              "| Z fps (1/s) | client render e2e p50 (ms) |",
              "|---|---|---|---|---|"]
    for level in sorted(client_load):
        entries = client_load[level]
        rows = [e["row"] for e in entries]
        lines.append(
            f"| ×{level} "
            f"| {dash(median([_render_cost(e['report']) for e in entries]))} "
            f"| {dash(median([r['cpu_z'] for r in rows]), 2)} "
            f"| {dash(median([r['z_fps'] for r in rows]))} "
            f"| {e2e_cell(rows)} |")
    lines.append("")
    return lines


def exception_lines():
    """Table 4: the cells the current session cannot cover, and why."""
    lines = ["| raster passes (×) | All Edge: e2e p50 (ms) | All Edge: Z fps (1/s) "
             "| client render: e2e p50 (ms) | client render: Z fps (1/s) "
             "| Z decoder |",
             "|---|---|---|---|---|---|"]
    hardware = collect("hardware_codec")
    for level in (16, 32, 64):
        cells = []
        for pattern in ("All Edge", "client render"):
            entries = [e for e in hardware
                       if load_of(e["report"]) == level
                       and placement_of(e["report"]) == pattern]
            cells.append([e["row"] for e in entries])
        edge, client = cells
        decoders = set()
        for entry in hardware:
            if load_of(entry["report"]) == level:
                resources = (entry["report"].get("environment") or {}).get("resources") or {}
                decoders.add((resources.get("z") or {}).get("decoder") or "—")
        decoder = (decoders.pop() if len(decoders) == 1
                   else "mixed: " + ", ".join(sorted(decoders)))
        lines.append(
            f"| ×{level} "
            f"| {dash(median([r['e2e'] for r in edge])) if edge else '—'} "
            f"| {dash(median([r['z_fps'] for r in edge])) if edge else '—'} "
            f"| {dash(median([r['e2e'] for r in client])) if client else '—'} "
            f"| {dash(median([r['z_fps'] for r in client])) if client else '—'} "
            f"| `{decoder}` |")
    lines += ["", "| run | conditions | n (runs) | e2e p50 (ms) | Z fps (1/s) "
              "| why it is not a grid row |",
              "|---|---|---|---|---|---|"]
    for entry in collect("legacy_fallback"):
        report = entry["report"]
        x_fps = ((report.get("summary") or {}).get("x_fps") or {}).get("p50")
        moved = "pipeline moved to Y" if (x_fps or 0) < 5 else "pipeline stayed on X"
        lines.append(
            f"| legacy fallback, calibrated | 720p60, medium, 200 ms for 15 s, {moved} | 1 "
            f"| {dash(entry['row']['e2e'])} | {dash(entry['row']['z_fps'])} "
            f"| the thresholds are environment settings, not a plan field |")
    # The local floor used to be listed here; it now opens section 1 as the row
    # every remote configuration is read against, so it is not repeated.
    lines.append("")
    return lines


def _first_date(base):
    """Earliest report date in a dataset, for folders that predate manifests.

    The date comes from the run id (``20261201-150445``) because those reports do
    not carry a ``date`` field of their own.
    """
    dates = []
    for path in (base / "runs").glob("*/*.json"):
        stem = path.stem
        if len(stem) >= 8 and stem[:8].isdigit():
            dates.append(f"{stem[:4]}-{stem[4:6]}-{stem[6:8]}")
    return min(dates) if dates else "—"


def catalogue_lines():
    """The history document's catalogue: what is current, what is kept."""
    lines = ["| dataset | measured | commit | runs | cells | verdict | status |",
             "|---|---|---|---|---|---|---|"]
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
        verdict = (f"{ok}/{cells} ok" + (f", {bad} failed" if bad else "")) if cells else "—"
        status = ("current" if dataset == LATEST
                  else STATUS.get(dataset, "kept (cannot be re-measured)"))
        lines.append(f"| `{dataset}/` | {started} | `{commit or 'see README'}` | {runs} "
                     f"| {cells or '—'} | {verdict} | {status} |")
    lines.append("")
    return lines


REGIONS = {
    DOC: ("baseline", "combinations", "curves", "exceptions"),
    HISTORY: ("catalogue",),
}

FULL_SHEET = ROOT / "docs" / "reports" / LATEST / "sheets.md"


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
    lines = [f"# Per-run evidence — `{LATEST}`", "",
             "Generated by `tools/results_sheet.py --full`. Every row here is one run;",
             "the documents quote the medians.", ""]
    for key in sorted(combinations(runs), key=lambda k: (ORDER.index(k[0])
                                                         if k[0] in ORDER else 99,
                                                         k[1], k[2], k[3])):
        placement, video, workload, condition = key
        entries = (e for e in runs
                   if (placement_of(e["report"]), video_of(e["report"]),
                       workload_of(e["report"]), condition_of(e["report"])) == key)
        lines += [f"## {placement} · {video} · {workload} · {condition}", "",
                  "| report | date | e2e p50 (ms) | p90 (ms) | max (ms) | Z fps (1/s) "
                  "| ticks/s (1/s) | CPU X/Y/Z (cores) | verdict |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for entry in entries:
            report, row = entry["report"], entry["row"]
            cpu = " / ".join(dash(row[f"cpu_{t}"], 2) for t in ("x", "y", "z"))
            verdict = "ok" if row["valid"] else "✗ " + row["reason"]
            lines.append(
                f"| `{entry['id']}` | {report.get('date', '—')} "
                f"| {dash(row['e2e'])} | {dash(row['p90'])} | {dash(row['max'])} "
                f"| {dash(row['z_fps'])} | {dash(row['ticks'])} | {cpu} | {verdict} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update both documents")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if either document is out of date")
    parser.add_argument("--full", action="store_true",
                        help=f"also write the per-run sheets to {FULL_SHEET.name}")
    args = parser.parse_args(argv)

    regions = build_regions()
    texts, stale = {}, []
    for path, names in REGIONS.items():
        if not path.exists():
            raise SystemExit(f"{path.name} does not exist")
        texts[path] = path.read_text(encoding="utf-8")
        stale += [name for name in names
                  if read_region(texts[path], name) != regions[name].strip()]

    if args.check or not args.write:
        if stale:
            print(f"out of date in: {', '.join(stale)}")
            print("run tools/results_sheet.py --write")
            return 1
        print(f"both documents up to date ({sum(1 for _ in REGIONS)} files, "
              f"{len(collect(LATEST))} runs)")
        # WS6: the table can only show what ran, so say how much of the design that is.
        try:
            import tools.coverage as coverage
            missing, _ = coverage.report(quiet=True)
            required = len(coverage.expand(coverage.load_design())[0])
            print(f"coverage: {required - len(missing)} of {required} required "
                  f"cells measured"
                  + (f" ({len(missing)} missing - run tools/coverage.py)"
                     if missing else ""))
        except Exception as exc:          # never let this hide a real problem
            print(f"coverage: unavailable ({exc})")
        return 0

    for path, names in REGIONS.items():
        text = texts[path]
        for name in names:
            text = replace_region(text, name, regions[name])
        path.write_text(text, encoding="utf-8")
    print(f"wrote {DOC.name} and {HISTORY.name}: refreshed {', '.join(stale) or 'nothing'}")
    if args.full or FULL_SHEET.exists():
        runs = collect(LATEST)
        FULL_SHEET.write_text(full_sheets(runs), encoding="utf-8")
        print(f"wrote {FULL_SHEET.relative_to(ROOT)} ({len(runs)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
