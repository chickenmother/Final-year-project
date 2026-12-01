"""WS4.2: build the cross-pattern comparison from Y's reports.

Examples
--------
    python tools/compare_reports.py --workload medium
    python tools/compare_reports.py --ids 20261124-120640,20261124-115317 ^
        --out logs/reports/comparison.md --csv logs/reports/comparison.csv

By default it picks the newest report per placement from ``logs/reports`` and
prints a markdown table (e2e latency, the tier that rendered/encoded, per-task
p50s and the Offload A/B upload).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import compare as cmp  # noqa: E402
from common import graph as graph_mod  # noqa: E402
from common import report as report_mod  # noqa: E402


def _load_dir(directory):
    """Every report in ``directory`` — per-run folders and legacy flat files."""
    reports = []
    for path in report_mod.iter_reports(directory):
        try:
            reports.append(cmp.load(path))
        except (OSError, ValueError):
            continue
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", default=str(ROOT / "logs" / "reports"),
                        help="report directory (default: %(default)s)")
    parser.add_argument("--ids", default=None,
                        help="comma-separated report ids (skip auto-selection)")
    parser.add_argument("--placement", default=None,
                        help="comma-separated placements to include")
    parser.add_argument("--workload", default=None,
                        help="only reports for this workload (light/medium/heavy)")
    parser.add_argument("--baseline", default="all_cloud",
                        help="placement used for the deltas (default: %(default)s)")
    parser.add_argument("--out", default=None,
                        help="write the markdown table here")
    parser.add_argument("--csv", default=None, help="write the CSV here")
    parser.add_argument("--json", action="store_true",
                        help="print the rows as JSON instead of markdown")
    parser.add_argument("--min-z-fps", type=float, default=cmp.MIN_Z_FPS,
                        help="rows whose Z fps is below this are marked invalid "
                             "(default: %(default)s)")
    parser.add_argument("--require-valid", action="store_true",
                        help="exit 2 if any row is invalid (a campaign gate)")
    parser.add_argument("--aggregate", action="store_true",
                        help="one row per configuration (n/median/min/max) instead "
                             "of one row per run")
    parser.add_argument("--png", default=None,
                        help="aggregate figure (bar = median, whisker = min/max); "
                             "implies --aggregate")
    args = parser.parse_args(argv)
    if args.png:
        args.aggregate = True

    directory = Path(args.reports)
    if args.ids:
        reports = [report_mod.load(directory, name.strip())
                   for name in args.ids.split(",") if name.strip()]
        rows = cmp.annotate(cmp.add_deltas(
            (cmp.aggregate([cmp.summarise(report) for report in reports])
             if args.aggregate
             else [cmp.summarise(report) for report in reports]),
            baseline=args.baseline), min_z_fps=args.min_z_fps)
    else:
        placements = (tuple(part.strip() for part in args.placement.split(","))
                      if args.placement else None)
        rows = cmp.compare(_load_dir(directory), baseline=args.baseline,
                           placements=placements, workload=args.workload,
                           min_z_fps=args.min_z_fps,
                           aggregate_runs=args.aggregate)

    if not rows:
        print("no reports matched")
        return 2
    print(json.dumps(rows, indent=2) if args.json else cmp.markdown(rows))
    paths = cmp.write_outputs(rows, args.out, args.csv)
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    if args.png:
        made = graph_mod.bars_png(rows, args.png,
                                  heading="e2e median per configuration "
                                          "(whiskers = run min/max)")
        print(f"png: {made}")
    invalid = [row for row in rows if not row.get("valid")]
    if invalid:
        print(f"invalid rows: {len(invalid)} of {len(rows)}", file=sys.stderr)
        for row in invalid:
            print(f"  {row.get('id')} ({row.get('placement')}): "
                  f"{row.get('invalid_reason')}", file=sys.stderr)
        if args.require_valid:
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
