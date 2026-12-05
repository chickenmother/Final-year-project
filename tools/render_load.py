"""Render-load sweep: cost, achieved fps, and the implied capacity per tier.

WS5 H. Reads the reports produced by the `ws5_ovd*` plans (a plan field
`render_overdraw` sets how many times the scene is drawn per frame with the
pixels unchanged) and prints one row per (placement, overdraw):

  * `e2e`, `z_fps` - what the run actually achieved (the testbed targets 60 Hz,
    so a tier that cannot keep up shows up as fps below 60, not as a cap);
  * `render`, `present`, `encode` - the per-frame stage costs that explain it;
  * `implied fps` - 1000 / (the stages that tier must finish for one frame).
    That is derived, not measured: it is what the tier *could* sustain if the
    60 Hz tick were not the limit, which is how the headroom above 60 fps is
    quoted for X and Y.

Usage:
  python tools/render_load.py --reports logs/reports --out docs/reports/render_load/comparison_render_load.md
"""
import argparse
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp          # noqa: E402
import common.report as report_mod    # noqa: E402

TICK_BUDGET_MS = 1000.0 / 60.0        # one frame at the 60 Hz tick


def _p50(summary, key):
    return (summary.get(key) or {}).get("p50")


def _task(env, name, tier):
    return (((env.get("task_stats") or {}).get(name) or {}).get(tier) or {}).get("p50")


def sweep_rows(reports_dir, ids=None):
    """One row per (plan, overdraw): means over the repeats, plus capacity."""
    groups = {}
    if ids:
        paths = [Path(reports_dir) / str(rid) / (str(rid) + ".json") for rid in ids]
    else:
        paths = sorted(Path(reports_dir).glob("*/*.json"))
    for path in paths:
        try:
            report = report_mod.load(str(path.parent), path.stem)
        except Exception:
            continue
        plan = report.get("plan") or {}
        if not plan.get("render_overdraw"):
            continue                      # not a render-load run
        env = report.get("environment") or {}
        overdraw = int(env.get("render_overdraw") or plan.get("render_overdraw") or 1)
        key = (report["summary"], plan, env, overdraw)
        groups.setdefault((plan.get("name"), plan.get("placement"), overdraw),
                          []).append(key)
    rows = []
    for (name, placement, overdraw), runs in groups.items():
        def med(getter):
            values = [getter(*run) for run in runs]
            values = [float(v) for v in values if isinstance(v, (int, float))]
            return statistics.median(values) if values else None

        env = runs[0][2]
        on_client = str(env.get("render_tier") or "").upper() == "Z"
        # Who renders decides where the render cost lives: End Z records it as
        # z_render, while an edge-rendered row leaves that at 0 and records the
        # cost as Y's "render" task. Reading the wrong one silently drops the
        # biggest term (it made All Edge look like encode-only).
        if on_client:
            render = med(lambda s, p, e, o: _p50(s, "z_render"))
        else:
            render = med(lambda s, p, e, o: _task(e, "render", "Y"))
        present = med(lambda s, p, e, o: _p50(s, "present"))
        decode = med(lambda s, p, e, o: _p50(s, "z_decode"))
        encode = med(lambda s, p, e, o: (_task(e, "encode", "Y")
                                         or _p50(s, "y_encode")))
        cpu_z = med(lambda s, p, e, o: (s.get("cpu_z") or {}).get("p50"))
        cpu_y = med(lambda s, p, e, o: (s.get("cpu_y") or {}).get("p50"))
        client_ms = None
        server_ms = None
        if on_client:
            client_ms = sum(v for v in (render, present) if v)
        else:
            server_ms = sum(v for v in (render, present, encode) if v)
        rows.append({
            "name": name, "placement": placement, "overdraw": overdraw,
            "n": len(runs), "on_client": on_client,
            "e2e": med(lambda s, p, e, o: _p50(s, "e2e_raw")),
            "z_fps": med(lambda s, p, e, o: _p50(s, "z_fps")),
            "render": render, "present": present, "decode": decode,
            "encode": encode, "cpu_z": cpu_z, "cpu_y": cpu_y,
            "client_ms": client_ms, "server_ms": server_ms,
            "implied": (1000.0 / client_ms) if client_ms
                       else (1000.0 / server_ms) if server_ms else None,
        })
    rows.sort(key=lambda row: (row["placement"], row["overdraw"]))
    return rows


def _fmt(value, digits=1):
    return "—" if value is None else f"{value:.{digits}f}"


def markdown(rows):
    lines = [
        "| placement | overdraw | n | e2e p50 | Z fps | render | present | encode | "
        "ms/frame at the limiting tier | implied fps | CPU Z / Y (cores) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        limiting = row["client_ms"] if row["client_ms"] else row["server_ms"]
        who = "Z" if row["client_ms"] else "Y"
        lines.append(
            f"| {row['placement']} | x{row['overdraw']} | {row['n']} "
            f"| {_fmt(row['e2e'])} ms | {_fmt(row['z_fps'])} "
            f"| {_fmt(row['render'], 2)} | {_fmt(row['present'], 2)} "
            f"| {_fmt(row['encode'], 2)} "
            f"| **{who} {_fmt(limiting, 2)}** "
            f"| {_fmt(row['implied'], 0)} "
            f"| {_fmt(row['cpu_z'], 2)} / {_fmt(row['cpu_y'], 2)} |")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", default=str(ROOT / "logs" / "reports"))
    parser.add_argument("--manifest", default=None,
                        help="session manifest whose cells define the sweep "
                             "(keeps an aborted or older session out of the table)")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    ids = None
    if args.manifest:
        import json
        data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        ids = [cell["report"] for cell in data.get("cells", [])
               if cell.get("report") and cell.get("ok")]
    rows = sweep_rows(args.reports, ids)
    if not rows:
        print("no render-overdraw reports found")
        return 1
    text = markdown(rows)
    print(text)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        print(f"\nwritten: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
