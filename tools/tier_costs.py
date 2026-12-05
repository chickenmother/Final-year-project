"""Print the "who pays" table for an archived dataset.

  python tools/tier_costs.py --dataset campaign_v3

Per cell: CPU per tier (cores of one process, median of the repeats), the total,
RSS, and where the client's per-frame time went. This is the table an argument
about *placement* needs: it shows which tier pays for a pattern, and it is the
one number set that a latency column cannot express.

Columns are medians of the per-run medians, like every other table in this repo:
a mean over pooled samples would be dominated by the run with the longest tail.
"""
import argparse
import collections
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp            # noqa: E402
import common.report as report_mod       # noqa: E402

CPU_KEYS = ("cpu_x", "cpu_y", "cpu_z")
STAGE_KEYS = ("z_decode", "copy", "present", "z_render")


def median(values):
    clean = [v for v in values if v is not None]
    return statistics.median(clean) if clean else None


def _fmt(value, digits=2):
    return "—" if value is None else f"{float(value):.{digits}f}"


def cell_costs(runs):
    """Aggregate one cell (a list of reports) into the row this table prints."""
    summary = [report.get("summary") or {} for report in runs]
    envs = [report.get("environment") or {} for report in runs]
    placement = ((runs[0].get("plan") or {}).get("placement") or "").lower()

    def metric(key):
        return median([(block.get(key) or {}).get("p50") for block in summary])

    def task(name, tier):
        return median([(((env.get("task_stats") or {}).get(name) or {})
                        .get(tier) or {}).get("p50") for env in envs])

    cpu = {key: metric(key) for key in CPU_KEYS}
    stages = {key: metric(key) for key in STAGE_KEYS}
    # A client_render row has no codec: its per-frame cost is render + present.
    # Every other pattern decodes, converts and presents, and does not render the
    # game on Z at all — so those three stages are its per-frame cost.
    if placement == "client_render":
        parts = ("z_render", "present")
    else:
        parts = ("z_decode", "copy", "present")
    z_frame = sum(stages.get(key) or 0 for key in parts)
    return {
        "n": len(runs),
        "placement": placement,
        "e2e": metric("e2e_raw"),
        "z_fps": metric("z_fps"),
        "ticks": metric("ticks_per_s") or ((runs[0].get("environment") or {})
                                           .get("ticks_per_s")),
        "cpu": cpu,
        "total": sum(v for v in cpu.values() if v),
        "rss": {key: metric(key) for key in ("rss_x", "rss_y", "rss_z")},
        "stages": stages,
        "z_parts": parts,
        "z_frame": z_frame or None,
        "y_render": task("render", "Y"),
        "y_encode": task("encode", "Y"),
    }


def table(dataset_dir, plan_filter=None):
    """Markdown rows, one per cell, for a dataset folder (``docs/reports/<name>``)."""
    runs_dir = pathlib.Path(dataset_dir) / "runs"
    if not runs_dir.is_dir():
        raise SystemExit(f"{runs_dir} not found")
    cells = collections.OrderedDict()
    skipped = 0
    for path in sorted(runs_dir.glob("*/*.json")):
        try:
            report = report_mod.load(str(runs_dir), path.stem)
        except Exception:
            continue
        # A row whose declared render load was not applied would dilute exactly
        # the column this table exists to report, so it is dropped like the
        # sheets drop it (and counted, so the drop is visible).
        if not cmp.load_applied(report):
            skipped += 1
            continue
        plan = (report.get("plan") or {}).get("name") or path.stem
        if plan_filter and plan_filter.lower() not in plan.lower():
            continue
        cells.setdefault(plan, []).append(report)

    lines = ["| cell | n | e2e p50 | ticks/s | Z fps | X | Y | Z | total cores "
             "| RSS X / Y / Z (MB) | Z per frame (ms) | Y render / encode (ms) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for plan, runs in cells.items():
        cost = cell_costs(runs)
        cpu = cost["cpu"]
        stages = cost["stages"]
        labels = {"z_decode": "decode", "copy": "copy", "present": "present",
                  "z_render": "render"}
        split = " + ".join(f"{labels[key]} {_fmt(stages[key], 1)}"
                           for key in cost["z_parts"])
        lines.append(
            f"| {plan} | {cost['n']} | {_fmt(cost['e2e'], 1)} "
            f"| {_fmt(cost['ticks'], 1)} | {_fmt(cost['z_fps'], 1)} "
            f"| {_fmt(cpu['cpu_x'])} | {_fmt(cpu['cpu_y'])} "
            f"| {_fmt(cpu['cpu_z'])} | {_fmt(cost['total'])} "
            f"| {_fmt(cost['rss']['rss_x'], 0)} / {_fmt(cost['rss']['rss_y'], 0)} "
            f"/ {_fmt(cost['rss']['rss_z'], 0)} "
            f"| {split} = {_fmt(cost['z_frame'], 1)} "
            f"| {_fmt(cost['y_render'], 1)} / {_fmt(cost['y_encode'], 1)} |")
    return lines, skipped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True,
                        help="folder under docs/reports, e.g. campaign_v3")
    parser.add_argument("--plan", default=None, help="keep cells whose name matches")
    parser.add_argument("--out", default=None, help="write markdown here")
    args = parser.parse_args(argv)

    lines, skipped = table(ROOT / "docs" / "reports" / args.dataset, args.plan)
    if skipped:
        print(f"{skipped} run(s) excluded: declared load not applied", file=sys.stderr)
    text = "\n".join(lines)
    if args.out:
        pathlib.Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out} ({len(lines) - 2} cells)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
