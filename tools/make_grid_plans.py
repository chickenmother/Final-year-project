"""Generate the plan files for every cell of the test grid that is still missing.

The grid is: **5 placements** (legacy excluded) x **2 video modes** x **3 load
levels** x **2 latency conditions**. 17 of those combinations are measured; the
ones listed below are not, and each becomes a plan file here so the next session
is one command instead of twenty-six hand-written JSON files.

  python tools/make_grid_plans.py            # write the missing plans
  python tools/make_grid_plans.py --dry-run  # list them
  python tools/make_grid_plans.py --force    # rewrite even if the file exists

Plans are named ``grid_<placement>_<video>_<load>_<condition>.json`` and are
validated by ``tools/check_plans.py`` like every other plan in the library.
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLANS = ROOT / "tools" / "plans"

TASKS_OFFLOAD_C = {"A": "X", "B": "X", "C": "X", "D": "Y", "E": "Y", "L": "X"}

LABEL = {
    "all_cloud": "All Cloud",
    "offload_ab": "Offload A/B",
    "offload_c": "Offload D/E (A,B,C on X, D,E on Y)",
    "all_edge": "All Edge",
    "client_render": "client render (D,E on Z)",
}
VIDEO = {
    "720p60": {"size": "1280x720", "fps": 60},
    "1080p60": {"size": "1920x1080", "fps": 60},
}
CONDITION = {
    "100ms": ("100 ms injected", [{"at_s": 0, "kind": "delay", "delay_ms": 100}]),
    "spike": ("300 ms spike (5 s at t=25)", [{"at_s": 25, "kind": "delay",
                                             "delay_ms": 300, "hold_s": 5}]),
}
# client render never crosses the X<->Y leg, so its plans carry no delay event and
# the table reports "none (real link)" for it by design (see tests_result.md).
NO_CROSSING = {"client_render"}

# Every combination that is not measured yet. Offload D/E is listed separately for the
# 100 ms condition because its existing plans run on the real link, which makes its
# row incomparable on latency.
MISSING = [
    # 720p60 - the heavy workload exists only for client render today
    ("all_cloud", "720p60", "heavy", "100ms"),
    ("offload_ab", "720p60", "heavy", "100ms"),
    ("offload_c", "720p60", "heavy", "100ms"),
    ("all_edge", "720p60", "heavy", "100ms"),
    # 720p60 - Offload D/E comparable on latency at last
    ("offload_c", "720p60", "medium", "100ms"),
    ("offload_c", "720p60", "stress", "100ms"),
    # 720p60 - the spike block covers All Cloud, All Edge, client render, legacy
    ("offload_ab", "720p60", "medium", "spike"),
    ("offload_c", "720p60", "medium", "spike"),
    # 1080p60 - the column currently has client render only
    ("all_cloud", "1080p60", "medium", "100ms"),
    ("offload_ab", "1080p60", "medium", "100ms"),
    ("offload_c", "1080p60", "medium", "100ms"),
    ("all_edge", "1080p60", "medium", "100ms"),
    ("all_cloud", "1080p60", "heavy", "100ms"),
    ("offload_ab", "1080p60", "heavy", "100ms"),
    ("offload_c", "1080p60", "heavy", "100ms"),
    ("all_edge", "1080p60", "heavy", "100ms"),
    ("client_render", "1080p60", "heavy", "100ms"),
    ("all_cloud", "1080p60", "stress", "100ms"),
    ("offload_ab", "1080p60", "stress", "100ms"),
    ("offload_c", "1080p60", "stress", "100ms"),
    ("all_edge", "1080p60", "stress", "100ms"),
    ("client_render", "1080p60", "stress", "100ms"),
    # 1080p60 transients - the same streaming cells under the spike. client render is
    # absent on purpose: it never crosses the injected leg, so a spike variant would
    # measure the same thing as its medium row (see tests_result.md's footnote).
    ("all_cloud", "1080p60", "medium", "spike"),
    ("offload_ab", "1080p60", "medium", "spike"),
    ("offload_c", "1080p60", "medium", "spike"),
    ("all_edge", "1080p60", "medium", "spike"),
    # transients while the renderer is loaded: the realistic bad case (busy server
    # plus a link hiccup). Listed last because they are the least essential.
    ("all_cloud", "720p60", "heavy", "spike"),
    ("offload_ab", "720p60", "heavy", "spike"),
    ("offload_c", "720p60", "heavy", "spike"),
    ("all_edge", "720p60", "heavy", "spike"),
    ("all_cloud", "720p60", "stress", "spike"),
    ("offload_ab", "720p60", "stress", "spike"),
    ("offload_c", "720p60", "stress", "spike"),
    ("all_edge", "720p60", "stress", "spike"),
    ("all_cloud", "1080p60", "heavy", "spike"),
    ("offload_ab", "1080p60", "heavy", "spike"),
    ("offload_c", "1080p60", "heavy", "spike"),
    ("all_edge", "1080p60", "heavy", "spike"),
    ("all_cloud", "1080p60", "stress", "spike"),
    ("offload_ab", "1080p60", "stress", "spike"),
    ("offload_c", "1080p60", "stress", "spike"),
    ("all_edge", "1080p60", "stress", "spike"),
]


def plan_for(placement, video, load, condition):
    """The plan body for one grid cell."""
    label, events = CONDITION[condition]
    if placement in NO_CROSSING:
        events, label = [], "no X<->Y crossing"
    plan = {
        "name": (f"Grid - {LABEL[placement]} - {video}, {load}, {label}"),
        "warmup_s": 5,
        "duration_s": 60,
        "seed": 12345,
        "workload": "medium" if load == "stress" else load,
        "mode": "auto",
        "video_preset": "current",
        "placement": "custom" if placement == "offload_c" else placement,
        "input_pattern": "strafe",
    }
    if load == "stress":
        plan["render_overdraw"] = 32
    if placement == "client_render":
        plan["y_video"] = dict(VIDEO[video])
    else:
        plan["x_video"] = dict(VIDEO[video])
        plan["y_video"] = dict(VIDEO[video])
    if placement == "offload_c":
        plan["placement_tasks"] = dict(TASKS_OFFLOAD_C)
    plan["events"] = events
    return plan


def filename(placement, video, load, condition):
    return f"grid_{placement}_{video}_{load}_{condition}.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    args = parser.parse_args(argv)

    written = skipped = 0
    order = []
    for placement, video, load, condition in MISSING:
        path = PLANS / filename(placement, video, load, condition)
        order.append(path.stem)
        if path.exists() and not args.force:
            skipped += 1
            continue
        body = plan_for(placement, video, load, condition)
        if args.dry_run:
            print(f"would write {path.name}: {body['name']}")
        else:
            path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        written += 1
    if not args.dry_run:
        # The run order is the list order: most valuable cells first, so a session
        # that has to be cut short still fills the top of the grid.
        (PLANS / "grid_order.txt").write_text("\n".join(order) + "\n", encoding="utf-8")
    verb = "listed" if args.dry_run else "written"
    print(f"{written} plan(s) {verb}, {skipped} already present "
          f"({len(MISSING)} grid combinations in total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
