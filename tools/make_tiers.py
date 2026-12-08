"""Split the grid into tiers, explicitly, and prove the split is a partition.

The 2026-12-06 session lost a cell to an index: `rerun_all.ps1` sliced the priority
list as `$gridOrder[0..10]`, which is eleven plans, so the twelfth - the All Edge
1080p60 medium cell - fell into `grid_rest`, a step that never ran. Nothing noticed,
because the session only reports on the datasets it *invokes*.

This module makes the split data instead of arithmetic:

* the tiers are written to ``tools/plans/tiers.json`` with a name each, and
* :func:`partition_problems` proves they cover ``grid_order.txt`` exactly once.

The boundary between tiers is a judgement about what belongs together (baseline
conditions first, then capacity, then spikes); the *partition* is not a judgement and
is checked. Run ``python tools/make_tiers.py`` to regenerate, or
``python tools/make_tiers.py --check`` to verify what is on disk.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ORDER = ROOT / "tools" / "plans" / "grid_order.txt"
TIERS = ROOT / "tools" / "plans" / "tiers.json"

# Where each tier ends, counted in the priority order above. Chosen by content:
# the 1080p30 baseline cells (the rate the system shipped with), then the 100 ms
# baseline cells (including all four 1080p60 medium), then the 1080p60 capacity
# cells, then every spike. 4 + 12 + 10 + 20 = 46.
BOUNDARIES = (
    ("tier0_1080p30_baseline", 4),
    ("tier1_100ms_baseline", 16),
    ("tier2_1080p60_capacity", 26),
    ("tier3_real_link", 48),          # pending: the no-injection twin of every 100 ms cell
    ("tier4_spikes", None),
)


def read_order():
    """The priority list, one plan stem per line."""
    return [line.strip() for line in ORDER.read_text(encoding="utf-8").split("\n")
            if line.strip()]


def build(order=None):
    """``{tier name: [plan stems]}`` from the priority order and the boundaries."""
    order = order if order is not None else read_order()
    tiers, start = {}, 0
    for name, end in BOUNDARIES:
        stop = len(order) if end is None else min(end, len(order))
        tiers[name] = order[start:stop]
        start = stop
    return tiers


def partition_problems(tiers, order=None):
    """Reasons the tiers are not a partition of ``order``; empty means they are.

    This is the check that would have caught the lost cell: a plan in no tier, a plan
    in two tiers, or a tier naming a plan that does not exist.
    """
    order = order if order is not None else read_order()
    problems = []
    seen = {}
    for name, plans in tiers.items():
        if not plans:
            problems.append(f"tier {name!r} is empty")
        for plan in plans:
            seen.setdefault(plan, []).append(name)
    for plan, where in sorted(seen.items()):
        if len(where) > 1:
            problems.append(f"{plan} is in more than one tier: {', '.join(where)}")
        if plan not in order:
            problems.append(f"{plan} is in a tier but not in grid_order.txt")
    missing = [plan for plan in order if plan not in seen]
    for plan in missing:
        problems.append(f"{plan} is in grid_order.txt but in no tier")
    extra = [plan for plan in seen if plan not in order]
    if len(seen) - len(extra) != len(order):
        problems.append(f"tiers cover {len(seen) - len(extra)} of {len(order)} plans")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="verify tiers.json instead of writing it")
    args = parser.parse_args(argv)

    order = read_order()
    if args.check:
        if not TIERS.exists():
            print(f"{TIERS.name} is missing; run tools/make_tiers.py")
            return 1
        on_disk = json.loads(TIERS.read_text(encoding="utf-8")).get("tiers") or {}
        problems = partition_problems(on_disk, order)
        if problems:
            for problem in problems:
                print("  " + problem)
            return 1
        counts = ", ".join(f"{name} {len(plans)}" for name, plans in on_disk.items())
        print(f"tiers partition all {len(order)} plans ({counts})")
        return 0

    tiers = build(order)
    problems = partition_problems(tiers, order)
    if problems:                       # a bug in BOUNDARIES, not in the data
        for problem in problems:
            print("  " + problem)
        return 1
    payload = {"generated_from": "tools/plans/grid_order.txt",
               "note": "Written by tools/make_tiers.py; checked by "
                       "tools/check_plans.py. The partition is asserted, the "
                       "boundaries are a judgement.",
               "tiers": tiers}
    TIERS.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    counts = ", ".join(f"{name} {len(plans)}" for name, plans in tiers.items())
    print(f"wrote {TIERS.name}: {counts} (total {sum(len(p) for p in tiers.values())})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
