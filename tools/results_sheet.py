"""Generate the tables of docs/tests_result.md and docs/test_history.md.

The prose in both documents is hand-written; every table between a pair of
``<!-- generated: ... -->`` markers is produced here, so a number cannot drift
from the run it claims to quote.

  python tools/results_sheet.py --check    # fail if either document is out of date
  python tools/results_sheet.py --write    # refresh both
  python tools/results_sheet.py --full     # also write the per-run sheets
"""
import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp  # noqa: E402, F401
import common.report as report_mod  # noqa: E402, F401

from tools.results.collect import (  # noqa: E402, F401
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
    run_row,
    session_mark,
    video_of,
    wire_mbps,
    workload_of,
)
from tools.results.registry import (  # noqa: E402, F401
    CENSOR_SHADOW_MS,
    CONDITION_ORDER,
    DOC,
    EXTRA,
    FULL_SHEET,
    HISTORY,
    KEPT,
    LATEST,
    LOCAL_DATASETS,
    ORDER,
    PLACEMENTS,
    REGIONS,
    ROOT,
    SPIKE_TITLE,
    STATUS,
    VIDEO_ORDER,
    WORKLOAD_ORDER,
    _rank,
    designed_cells,
    row_sort_key,
)
from tools.results.render import (  # noqa: E402, F401
    _first_date,
    _grid_header,
    _render_cost,
    _stage,
    baseline_lines,
    build_regions,
    catalogue_lines,
    combination_lines,
    curve_lines,
    exception_lines,
    full_sheets,
    read_region,
    region_markers,
    replace_region,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update both documents")
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if either document is out of date",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help=f"also write the per-run sheets to {FULL_SHEET.name}",
    )
    args = parser.parse_args(argv)

    regions = build_regions()
    texts, stale = {}, []
    for path, names in REGIONS.items():
        if not path.exists():
            raise SystemExit(f"{path.name} does not exist")
        texts[path] = path.read_text(encoding="utf-8")
        stale += [
            name
            for name in names
            if read_region(texts[path], name) != regions[name].strip()
        ]

    if args.check or not args.write:
        if stale:
            print(f"out of date in: {', '.join(stale)}")
            print("run tools/results_sheet.py --write")
            return 1
        print(
            f"both documents up to date ({sum(1 for _ in REGIONS)} files, "
            f"{len(collect(LATEST))} runs)"
        )
        # WS6: the table can only show what ran, so say how much of the design that is.
        try:
            import tools.coverage as coverage

            missing, _ = coverage.report(quiet=True)
            required = len(coverage.expand(coverage.load_design())[0])
            print(
                f"coverage: {required - len(missing)} of {required} required "
                "cells measured"
                + (
                    f" ({len(missing)} missing - run tools/coverage.py)"
                    if missing
                    else ""
                )
            )
        except Exception as exc:  # never let this hide a real problem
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
