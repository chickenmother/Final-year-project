"""Generate the data sheets of docs/tests_result.md from the archived reports.

The document's prose is written by hand; everything between a pair of
``<!-- generated: ... -->`` markers is produced here, so a number can never drift
from the report it claims to quote.

  python tools/results_sheet.py --write        # refresh docs/tests_result.md
  python tools/results_sheet.py --check        # fail if the file is out of date

Rows come from ``docs/reports/<dataset>/runs/<id>/<id>.json``; validity is
recomputed with ``common.compare`` so the verdict column matches the archive.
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

# In scope: the datasets whose numbers the report quotes (see §0 of the document).
DATASETS = (
    ("campaign_v3", "campaign_v3"),
    ("campaign_v3_b", "campaign_v3_b"),
    ("render_load", "render_load"),
    ("client_load", "client_load"),
    ("stress_matrix", "stress_matrix"),
    ("hardware_codec", "hardware_codec"),
    ("legacy_fallback", "legacy_fallback"),
    ("local_floor", "local_floor"),
)
OUT_OF_SCOPE = (
    ("campaign_3machine", "campaign v1, superseded by v3"),
    ("campaign_v2", "superseded by v3"),
    ("client_render", "the early n=2 matched pair, superseded by v3"),
    ("stress_set", "superseded by render_load; its 1080p conclusion was corrected"),
)

# Sheets are per pattern (option A): every run of a pattern, from every dataset.
PATTERNS = (
    ("all_cloud", "4.1 All Cloud"),
    ("offload_ab", "4.2 Offload A/B"),
    ("offload_c", "4.3 Offload C (A,B,C on X · D,E on Y)"),
    ("all_edge", "4.4 All Edge"),
    ("client_render", "4.5 client render (D,E on Z)"),
    ("legacy", "4.6 Legacy whole-pipeline fallback"),
    ("local", "4.7 Local play — the floor (no network)"),
)

OFFLOAD_C_TASKS = {"A": "X", "B": "X", "C": "X", "D": "Y", "E": "Y", "L": "X"}


def dash(value, digits=1):
    """A number for a table cell, or an em dash when the field is absent."""
    if value is None or value == "":
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def pattern_of(report, dataset=""):
    """Placement from the report, with a custom table resolved to its name."""
    plan = report.get("plan") or {}
    placement = (plan.get("placement") or "").lower()
    if dataset == "local_floor" or placement == "local":
        return "local"
    if not placement:
        placement = "legacy"
    if placement != "custom":
        return placement
    tasks = (plan.get("placement_tasks")
             or (report.get("environment") or {}).get("placement_table") or {})
    return "offload_c" if dict(tasks) == OFFLOAD_C_TASKS else "custom"


def load_applied(report):
    """True unless the plan asked for a render load the tier did not apply.

    The rule itself lives in `common.compare` so the sheets and the per-tier cost
    table cannot disagree about which rows are quotable.
    """
    return cmp.load_applied(report)



def injection(report):
    """``300 ms @ 25s for 5s`` per delay event — the injected latency timeline."""
    parts = []
    for event in (report.get("plan") or {}).get("events") or []:
        if event.get("kind") != "delay":
            continue
        text = (f"{int(event.get('delay_ms') or 0)} ms @ "
                f"{float(event.get('at_s') or 0):g}s")
        if event.get("hold_s") is not None:
            text += f" for {float(event['hold_s']):g}s"
        parts.append(text)
    return "; ".join(parts) or "none"


def resolution(report):
    """``1280x720@60`` from what the tier actually applied, not what was asked."""
    env = report.get("environment") or {}
    for block in (env.get("video_applied_y"), env.get("video_applied")):
        if block and block.get("size"):
            size = block["size"]
            fps = block.get("fps")
            head = f"{int(size[0])}x{int(size[1])}"
            return f"{head}@{int(fps)}Hz" if fps else head
    return "—"


def task(env, name, tier):
    return (((env.get("task_stats") or {}).get(name) or {}).get(tier) or {}).get("p50")


def collect():
    """Every in-scope run, tagged with its dataset, commit and pattern."""
    runs = []
    for dataset, folder in DATASETS:
        base = ROOT / "docs" / "reports" / folder
        if not base.is_dir():
            continue
        commits = set()
        for manifest in sorted(base.glob("*manifest*.json")):
            try:
                commits.add(json.loads(manifest.read_text(encoding="utf-8")).get("commit"))
            except Exception:
                pass
        commit = " + ".join(sorted(c for c in commits if c)) or "see README"
        for path in sorted(base.glob("runs/*/*.json")):
            try:
                report = report_mod.load(str(path.parent), path.stem)
            except Exception:
                continue
            row = cmp.summarise(report)
            problems = cmp.validity(row)
            row["valid"] = not problems
            row["invalid_reason"] = "; ".join(problems)
            runs.append({"dataset": dataset, "commit": commit, "report": report,
                         "row": row, "pattern": pattern_of(report, dataset)})
    return runs


def _median(values):
    clean = [v for v in values if v is not None]
    return statistics.median(clean) if clean else None


def provenance_lines(runs):
    """§0: per dataset, the commit it was measured on and how many runs it has."""
    lines = ["| dataset | commit | runs | patterns |", "|---|---|---|---|"]
    for dataset, _folder in DATASETS:
        mine = [r for r in runs if r["dataset"] == dataset]
        if not mine:
            continue
        commits = sorted({r["commit"] for r in mine})
        patterns = sorted({r["pattern"] for r in mine})
        lines.append(f"| `{dataset}/` | {' + '.join(commits)} | {len(mine)} "
                     f"| {', '.join(patterns)} |")
    lines += ["", "Deliberately **not** tabulated: " + "; ".join(
        f"`{name}/` ({why})" for name, why in OUT_OF_SCOPE) + ".", ""]
    return lines


def sheet_lines(pattern, label, runs):
    """One pattern's sheet: per-cell aggregate, then the two run tables."""
    all_mine = [r for r in runs if r["pattern"] == pattern]
    lines = [f"<!-- generated: sheet {pattern} -->", f"### {label}", ""]
    if not all_mine:
        lines += ["_No runs in the in-scope datasets._", "",
                  f"<!-- generated: end sheet {pattern} -->", ""]
        return lines
    mine = [r for r in all_mine if load_applied(r["report"])]
    skipped = len(all_mine) - len(mine)
    if skipped:
        lines += [f"_{skipped} run(s) excluded: the plan declared a render load "
                  f"the tier did not apply (measured before the knob reached it; "
                  f"they are listed below, marked ⚠)._", ""]

    cells = {}
    for entry in mine:
        row = entry["row"]
        # A legacy run is not a repeat of another legacy run: they differ by the
        # fallback thresholds (an env var the report does not record), so each is
        # its own line. Everything else groups by dataset + plan.
        identity = (entry["report"].get("id") if pattern == "legacy"
                    else "")
        key = (entry["dataset"], row.get("plan") or "—", row.get("placement"),
               identity)
        cells.setdefault(key, []).append(row)
    lines += ["**Per cell** — median of the repeats, validity recomputed; "
              "rows whose declared render load was not applied are excluded "
              "from the averages", "",
              "| dataset | cell | placement | n | e2e p50 | min–max | spread | "
              "e2e − n·rtt | ticks/s | Z fps | CPU core % X/Y/Z | verdict |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for (dataset, cell, placement, identity), rows in sorted(cells.items()):
        e2e = sorted(r["e2e_p50"] for r in rows if r.get("e2e_p50") is not None)
        if not e2e:
            continue
        median = statistics.median(e2e)
        spread = (e2e[-1] - e2e[0]) / median * 100 if median else 0
        first = rows[0]
        legs = cmp._legs(first)
        rtt = _median([r.get("rtt_p50") for r in rows])
        if first.get("render_tier") and str(first["render_tier"]).upper() == "Z":
            rtt = _median([r.get("rtt_zy_p50") for r in rows])
        beyond = (median - legs * rtt) if legs and rtt else None
        cpu = " / ".join(dash(_median([r.get(c) for r in rows]), 2)
                         for c in ("cpu_x", "cpu_y", "cpu_z"))
        ticks = _median([r.get("ticks_per_s") for r in rows])
        bad = sorted({r["invalid_reason"] for r in rows if not r["valid"]})
        if not bad:
            verdict = "ok"
        else:
            gates = sorted({reason.split(" ")[0] for reason in bad})
            verdict = f"✗ {', '.join(gates)} ({len(bad)}/{len(rows)})"
        label = cell if not identity else f"{cell} (`{identity}`)"
        lines.append(
            f"| {dataset} | {label} | {placement} | {len(rows)} "
            f"| {dash(median)} ms | {dash(e2e[0])}–{dash(e2e[-1])} "
            f"| {dash(spread, 1)} % | {dash(beyond)} ms | {dash(ticks)} "
            f"| {dash(_median([r.get('z_fps') for r in rows]))} | {cpu} | {verdict} |")
    lines.append("")
    lines += sheet_runs_table(all_mine)
    lines += sheet_resources(all_mine)
    lines += [f"<!-- generated: end sheet {pattern} -->", ""]
    return lines


def sheet_runs_table(mine):
    """Table A: one row per run — timing, network, and the conditions it ran under."""
    lines = ["**Runs — timing and network**", "",
              "| date | time | report | dataset | cell | warmup+dur | res@Hz | "
              "overdraw Y/Z | injection | e2e p50 | p90 | max | rtt xy | rtt yz | "
              "e2e − n·rtt | ticks/s | Z fps | verdict |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for entry in sorted(mine, key=lambda e: (e["dataset"], e["report"].get("id") or "")):
        report, row = entry["report"], entry["row"]
        plan = report.get("plan") or {}
        env = report.get("environment") or {}
        e2e = (report.get("summary") or {}).get("e2e_raw") or {}
        legs = cmp._legs(row)
        rtt = cmp._leg_rtt(row, row.get("rtt_p50"))
        beyond = (row["e2e_p50"] - legs * rtt) if legs and rtt and row.get("e2e_p50") else None
        over = (f"x{env.get('render_overdraw', 1)}"
                f" / x{env.get('client_overdraw', env.get('render_overdraw', 1))}")
        if not load_applied(report):
            verdict = "⚠ load not applied"
        else:
            verdict = "ok" if row["valid"] else "✗ " + (row["invalid_reason"] or "")
        lines.append(
            f"| {report.get('date', '—')} | {str(report.get('time', '—'))[:8]} "
            f"| `{report.get('id')}` | {entry['dataset']} | {plan.get('name') or '—'} "
            f"| {dash(plan.get('warmup_s'), 0)}+{dash(plan.get('duration_s'), 0)}s "
            f"| {resolution(report)} | {over} | {injection(report)} "
            f"| {dash(row.get('e2e_p50'))} | {dash(row.get('e2e_p90'))} "
            f"| {dash(e2e.get('max'))} | {dash(row.get('rtt_p50'))} "
            f"| {dash(row.get('rtt_zy_p50'))} | {dash(beyond)} "
            f"| {dash(row.get('ticks_per_s'))} | {dash(row.get('z_fps'))} "
            f"| {verdict} |")
    lines.append("")
    return lines


def sheet_resources(mine):
    """The second run table: CPU/RSS per tier and the per-frame stage costs."""
    lines = ["**Runs — resources and stages**", "",
             "| report | CPU cores X/Y/Z | machine % X/Y/Z | RSS X/Y/Z MB | "
             "Z decode/copy/present/render ms | Y render/encode ms | X fps "
             "| codec Y enc / Z dec | wire | stalls |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for entry in sorted(mine, key=lambda e: (e["dataset"], e["report"].get("id") or "")):
        report, row = entry["report"], entry["row"]
        env = report.get("environment") or {}
        res = env.get("resources") or {}
        logical = ((res.get("x") or {}).get("logical_cpus"),
                   (res.get("y") or {}).get("logical_cpus"),
                   (res.get("z") or {}).get("logical_cpus"))
        cores = [row.get("cpu_x"), row.get("cpu_y"), row.get("cpu_z")]
        machine = [round(c * 100.0 / n, 1) if c is not None and n else None
                   for c, n in zip(cores, logical)]
        channels = env.get("channels") or {}
        if channels.get("state_msgs"):
            wire = f"{round(channels['state_bytes'] / channels['state_msgs'])} B/msg"
        else:
            kb = env.get("frame_kb") or {}
            wire = " / ".join(f"{k} {dash(v, 1)} KB" for k, v in sorted(kb.items())
                              if v) or "—"
        # Only the viewer reports its decoder backend; a tier that encodes does not
        # name its encoder in the report, so that half is usually an em dash.
        encoder = ((res.get("x") or {}).get("encoder")
                   or (res.get("y") or {}).get("encoder"))
        decoder = (res.get("z") or {}).get("decoder")
        codec = f"{encoder or '—'} / {decoder or '—'}"
        x_fps = ((report.get("summary") or {}).get("x_fps") or {}).get("p50")
        lines.append(
            f"| `{report.get('id')}` "
            f"| {' / '.join(dash(c, 2) for c in cores)} "
            f"| {' / '.join(dash(m, 1) for m in machine)} "
            f"| {' / '.join(dash(row.get(k), 0) for k in ('rss_x', 'rss_y', 'rss_z'))} "
            f"| {' / '.join(dash(row.get(k), 1) for k in ('z_decode_p50', 'copy', 'present', 'z_render'))} "
            f"| {' / '.join(dash(task(env, n, 'Y'), 1) for n in ('render', 'encode'))} "
            f"| {dash(x_fps, 0)} "
            f"| {codec} | {wire} "
            f"| {row.get('stalls') if row.get('stalls') is not None else '—'} |")
    lines.append("")
    return lines


RECHECK_DIR = "recheck_20261205"


def _cell_key(report):
    """What identifies a cell across sessions: the plan and the two load knobs.

    ``client_overdraw`` mirrors ``render_overdraw`` on plans that load both tiers,
    and older runs recorded it as 1 while newer ones record xN; normalising the
    mirrored case keeps the two sessions comparable.
    """
    env = report.get("environment") or {}
    render_overdraw = int(env.get("render_overdraw") or 1)
    client_overdraw = int(env.get("client_overdraw") or 1)
    if client_overdraw == render_overdraw:
        client_overdraw = 1
    return ((report.get("plan") or {}).get("name") or "—",
            render_overdraw, client_overdraw)


def recheck_lines(official, recheck):
    """§5.9: the same cells, measured again on a later build, side by side."""
    def group(runs):
        cells = {}
        for entry in runs:
            report, row = entry["report"], entry["row"]
            # Drop rows whose declared load was not applied on both sides of the
            # comparison: the same plan appears in several folders, and pooling a
            # broken x32 row into the first-session median would attribute a
            # measurement fault to the build.
            if row.get("e2e_p50") is None or not cmp.load_applied(report):
                continue
            cells.setdefault(_cell_key(report), []).append((entry, row))
        return cells

    def first_session(cells):
        """Per cell, the *one* dataset with most runs — not a pool across sessions.

        A cell can appear in several archived folders (the same plan re-run in
        another session); averaging those together would invent a number no
        session measured. The largest single-dataset group wins, ties broken by
        the dataset order above, and the row names it.
        """
        order = {name: i for i, (name, _f) in enumerate(DATASETS)}
        picked = {}
        for key, entries in cells.items():
            by_dataset = {}
            for entry, row in entries:
                by_dataset.setdefault(entry["dataset"], []).append((entry, row))
            best = sorted(by_dataset.items(),
                          key=lambda kv: (-len(kv[1]), order.get(kv[0], 99)))[0]
            picked[key] = best
        return picked

    now, before = group(recheck), first_session(group(official))
    lines = []
    if not now:
        return [f"_No runs in `{RECHECK_DIR}/` yet._", ""]
    lines += ["| cell | first session | re-measured | Δ | why it moved |",
              "|---|---|---|---|---|"]
    for key in sorted(now, key=lambda k: (k[0], k[1], k[2])):
        plan, render_overdraw, client_overdraw = key
        new_rows = now[key]
        new_e2e = statistics.median([r["e2e_p50"] for _e, r in new_rows])
        new_dataset = new_rows[0][0]["dataset"]
        name = plan
        if render_overdraw > 1:
            name += f" · Y ×{render_overdraw}"
        if client_overdraw > 1:
            name += f" · Z ×{client_overdraw}"
        old = before.get(key)
        if not old:
            lines.append(f"| {name} | — | {dash(new_e2e)} ms "
                         f"({new_dataset}, n={len(new_rows)}) | — "
                         f"| first measured here |")
            continue
        old_name, old_rows = old
        old_e2e = statistics.median([r["e2e_p50"] for _e, r in old_rows])
        delta = new_e2e - old_e2e
        pct = (delta / old_e2e * 100) if old_e2e else 0
        rtt_old = _median([r.get("rtt_zy_p50") for _e, r in old_rows])
        rtt_new = _median([r.get("rtt_zy_p50") for _e, r in new_rows])
        # Only attribute a change to the hop when both probes are plausible: an
        # overloaded client reports a rtt_zy of seconds, which is a symptom of the
        # cell, not the cause of the difference.
        if (rtt_old and rtt_new and rtt_old < 50 and rtt_new < 50
                and abs(rtt_new - rtt_old) > 1.5):
            reason = f"Y↔Z hop {dash(rtt_old)} → {dash(rtt_new)} ms"
        elif abs(pct) >= 10:
            reason = "see the runs"
        else:
            reason = "within range"
        lines.append(
            f"| {name} | {old_e2e:.1f} ms ({old_name}, n={len(old_rows)}) "
            f"| {dash(new_e2e)} ms ({new_dataset}, n={len(new_rows)}) "
            f"| {delta:+.1f} ms ({pct:+.1f} %) | {reason} |")
    lines.append("")
    return lines


def collect_dir(folder):
    """Every run in one dataset folder, tagged the same way as ``collect``."""
    base = ROOT / "docs" / "reports" / folder
    runs = []
    if not base.is_dir():
        return runs
    for path in sorted(base.glob("runs/*/*.json")):
        try:
            report = report_mod.load(str(path.parent), path.stem)
        except Exception:
            continue
        row = cmp.summarise(report)
        problems = cmp.validity(row)
        row["valid"] = not problems
        row["invalid_reason"] = "; ".join(problems)
        runs.append({"dataset": folder, "commit": "see README", "report": report,
                     "row": row, "pattern": pattern_of(report, folder)})
    return runs


def generated_regions(runs):
    """The parts of the document that come from the reports.

    Separate regions because handwritten text sits between them: §0 provenance
    opens the document, §4 sheets follow the method sections, §5.9 compares the
    re-measurement with the first session.
    """
    provenance = "\n".join(provenance_lines(runs)).strip()
    sheets = []
    for pattern, label in PATTERNS:
        sheets += sheet_lines(pattern, label, runs)
    recheck = "\n".join(recheck_lines(runs, collect_dir(RECHECK_DIR))).strip()
    return {"provenance": provenance, "sheets": "\n".join(sheets).strip(),
            "recheck": recheck}


REGIONS = ("provenance", "sheets", "recheck")

def region_markers(name):
    return (f"<!-- generated: begin {name} -->", f"<!-- generated: end {name} -->")


def replace_region(text, name, block):
    """Swap one generated region, leaving every other byte of the file alone."""
    begin, end = region_markers(name)
    if begin not in text or end not in text:
        raise SystemExit(f"{name}: marker pair missing from the document")
    head, rest = text.split(begin, 1)
    tail = rest.split(end, 1)[1]
    return f"{head}{begin}\n{block}\n\n{end}{tail}"


def read_region(text, name):
    begin, end = region_markers(name)
    if begin not in text or end not in text:
        return None
    return text.split(begin, 1)[1].split(end, 1)[0].strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update the document")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if the document is out of date")
    parser.add_argument("--out", default=str(DOC))
    args = parser.parse_args(argv)

    runs = collect()
    if not runs:
        print("no in-scope runs found under docs/reports/")
        return 1
    regions = generated_regions(runs)
    doc = pathlib.Path(args.out)
    if not doc.exists():
        print(f"{doc} does not exist yet (use --write to create it)")
        return 1
    text = doc.read_text(encoding="utf-8")

    stale = [name for name in REGIONS
             if read_region(text, name) != regions[name].strip()]
    if args.check or not args.write:
        if stale:
            print(f"{doc.name} is out of date in: {', '.join(stale)}")
            print("run tools/results_sheet.py --write")
            return 1
        print(f"{doc.name}: up to date ({len(runs)} runs)")
        return 0

    for name in REGIONS:
        text = replace_region(text, name, regions[name])
    doc.write_text(text, encoding="utf-8")
    print(f"wrote {doc.name}: {len(runs)} runs, refreshed {', '.join(stale) or 'nothing'}")
    return 0



if __name__ == "__main__":
    raise SystemExit(main())

