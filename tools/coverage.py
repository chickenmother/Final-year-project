"""Compare the designed matrix with the cells that were actually measured.

The results table can only show what ran, so it cannot tell a reader - or me - that a
cell is *missing*. That gap cost a day: the table looked complete, and the missing
1080p60 heavy/stress cells were only found by reading it carefully.

This tool expands ``tools/plans/design.json`` into cells, reads the archived datasets,
and reports every designed cell that has no runs. A cell is excused only by a **waiver**
with a written reason, so "we did not measure it" is always a decision someone made
rather than something nobody noticed.

Exit codes: 0 when every required cell is measured or waived, 1 otherwise. That makes
it usable as a gate (``results_sheet.py --check`` runs it) and as a session report.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tools.results_sheet as sheet    # noqa: E402 - the cell definition lives there

DESIGN = ROOT / "tools" / "plans" / "design.json"


def load_design(path=None):
    return json.loads((path or DESIGN).read_text(encoding="utf-8"))


def expand(design):
    """``{(placement, video, load, condition)}`` for the cells the design requires.

    ``include`` rules select sub-cubes of the axes; a rule that omits an axis takes
    every value of it. Waivers are applied afterwards so the excluded cells can be
    reported with their reason instead of silently vanishing.
    """
    cells, waived = set(), {}
    for rule in design.get("include", []):
        placements = rule.get("placements", design["placements"])
        videos = rule.get("video", design["video"])
        loads = rule.get("loads", design["loads"])
        conditions = rule.get("conditions", design["conditions"])
        for placement in placements:
            for video in videos:
                for load in loads:
                    for condition in conditions:
                        cells.add((placement, video, load, condition))
    for waiver in design.get("waivers", []):
        for cell in list(cells):
            placement, video, load, condition = cell
            if ("placements" in waiver and placement not in waiver["placements"]):
                continue
            if ("video" in waiver and video not in waiver["video"]):
                continue
            if ("loads" in waiver and load not in waiver["loads"]):
                continue
            if ("conditions" in waiver and condition not in waiver["conditions"]):
                continue
            cells.discard(cell)
            waived[cell] = waiver.get("reason") or "no reason given"
    return cells, waived


def measured(datasets):
    """``{cell: run count}`` from the archived reports of ``datasets``."""
    counts = {}
    for dataset in datasets:
        base = ROOT / "docs" / "reports" / dataset / "runs"
        if not base.is_dir():
            continue
        for path in base.glob("*/*.json"):
            try:
                report = sheet.report_mod.load(str(base), path.stem)
            except Exception:
                continue
            if not sheet.cmp.load_applied(report):
                continue
            key = (sheet.placement_of(report), sheet.video_of(report),
                   sheet.workload_of(report), sheet.condition_of(report))
            counts[key] = counts.get(key, 0) + 1
    return counts


def report(design=None, datasets=None, quiet=False):
    """``(problems, lines)``: the missing cells and a printable summary."""
    design = design or load_design()
    if datasets is None:
        datasets = (sheet.LATEST,) + tuple(sheet.EXTRA)
    required, waived = expand(design)
    have = measured(datasets)
    missing = sorted(cell for cell in required if not have.get(cell))
    lines = [f"design: {len(required)} required cells, {len(waived)} waived "
             f"({len(required) + len(waived)} in the design)"]
    covered = len(required) - len(missing)
    lines.append(f"measured: {covered} of {len(required)} required cells")
    if missing:
        lines.append("")
        lines.append("MISSING (no runs in "
                     + ", ".join(datasets) + "):")
        for cell in missing:
            lines.append("  " + " | ".join(cell))
    if not quiet and waived:
        lines.append("")
        lines.append("waived:")
        for cell, reason in sorted(waived.items()):
            lines.append("  " + " | ".join(cell) + f"  -- {reason}")
    return missing, lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", default=None,
                        help="dataset to count (default: the current session + extras)")
    parser.add_argument("--quiet", action="store_true",
                        help="do not print the waived cells")
    args = parser.parse_args(argv)
    missing, lines = report(datasets=args.dataset, quiet=args.quiet)
    print("\n".join(lines))
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
