"""WS4.3: run a repeatable test matrix and build its comparison table.

Runs N repeats of each plan (round-robin), waits between runs so End Z can
re-attach, retries the "no End Z is connected" race, then writes the comparison
table plus a session manifest (commit, hosts, link timing, video freeze,
report ids).  Every row is judged by the validity gates, so a campaign cannot
quietly publish a bad cell.

Examples
--------
    python tools/run_matrix.py --y ws://127.0.0.1:8002 --repeat 3 ^
        --plan tools/plans/ws4_2_wan_100ms_all_cloud.json ^
        --plan tools/plans/ws4_2_wan_100ms_offload_ab.json ^
        --plan tools/plans/ws4_2_wan_100ms_all_edge.json ^
        --x-host 100.110.89.20 --out logs/reports/comparison_campaign.md

The runner only drives Middle Y; start X/Y/Z first (see docs/References/commands.md).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import campaign as camp          # noqa: E402
from common import compare as cmp            # noqa: E402
from common import graph as graph_mod        # noqa: E402
from common import notify as notify_mod      # noqa: E402
from common import report as report_mod      # noqa: E402
from common.testplan import TestPlan        # noqa: E402
from tools.panel.state_model import placement_label  # noqa: E402


def _git(*args):
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                             text=True, timeout=10)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def link_probe(host, port, samples=3, timeout=2.0):
    """TCP-connect timing to the X address Y dials (ms, min/median).

    The app-level RTT includes X's own queueing; this is the outside view of
    the path, recorded so a row's ``rtt`` can be sanity-checked later.
    """
    values = []
    for _ in range(max(1, samples)):
        started = time.perf_counter()
        try:
            with socket.create_connection((host, int(port)), timeout=timeout):
                values.append((time.perf_counter() - started) * 1000)
        except OSError:
            continue
    if not values:
        return {"host": host, "port": int(port), "ok": False}
    return {"host": host, "port": int(port), "ok": True,
            "min_ms": round(min(values), 2),
            "median_ms": camp.median(values), "samples": len(values)}


def is_link_drained(msg, max_rtt_ms):
    """True when Y reports X+Z connected, idle/finished, and RTT <= max_rtt_ms."""
    if not isinstance(msg, dict):
        return False
    if not msg.get("linked") or not msg.get("z_connected"):
        return False
    state = (msg.get("test") or {}).get("state")
    if state not in (None, "idle", "finished", "error"):
        return False
    rtt = msg.get("rtt")
    if rtt is None:
        return False
    try:
        val = float(rtt)
    except (TypeError, ValueError):
        return False
    return 0.0 < val <= float(max_rtt_ms)


def wait_for_link_drain(y_uri, max_rtt_ms, timeout_s=90.0, consecutive=2):
    """Wait until Y reports ``consecutive`` samples with RTT <= ``max_rtt_ms``.

    Returns ``(drained, elapsed_s, last_rtt)`` and never raises on socket or
    timeout errors so a matrix run can log a warning and continue.
    """
    import websockets

    started = time.monotonic()
    last_rtt = None

    async def _poll():
        nonlocal last_rtt
        streak = 0
        async with websockets.connect(y_uri) as ws:
            await ws.send(json.dumps({"type": "hello", "role": "panel"}))
            while True:
                remaining = float(timeout_s) - (time.monotonic() - started)
                if remaining <= 0:
                    return False
                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                if not isinstance(raw, str):
                    continue
                msg = json.loads(raw)
                if "rtt" in msg and msg.get("rtt") is not None:
                    try:
                        last_rtt = round(float(msg["rtt"]), 2)
                    except (TypeError, ValueError):
                        pass
                if is_link_drained(msg, max_rtt_ms):
                    streak += 1
                    if streak >= max(1, int(consecutive)):
                        return True
                else:
                    streak = 0

    try:
        ok = asyncio.run(_poll())
    except Exception:
        ok = False
    return ok, round(time.monotonic() - started, 2), last_rtt


def next_test_label(plan_path, repeat):
    """Return human-readable next-test placement label for ``run_matrix``."""
    try:
        plan = TestPlan.load(plan_path)
        name = placement_label(plan.placement, plan.placement_tasks)
    except Exception:
        name = camp.plan_name(plan_path)
    return f"{name} (#{repeat})"


def send_next_test(y_uri, label):
    """Best-effort send of the upcoming matrix placement label to Y dashboard."""
    import websockets

    async def _push():
        async with websockets.connect(y_uri, open_timeout=2.0) as ws:
            await ws.send(json.dumps({"cmd": "set_next_test", "label": str(label or "")}))

    try:
        asyncio.run(_push())
    except Exception:
        pass


def make_runner(y_uri, env_extra=None):
    """``run(plan_path) -> combined output`` by invoking tools/test_cli.py."""
    env = dict(os.environ, PYTHONUNBUFFERED="1", **(env_extra or {}))

    def run(plan_path):
        cmd = [sys.executable, str(ROOT / "tools" / "test_cli.py"),
               "--y", y_uri, "--plan", str(plan_path)]
        try:
            done = subprocess.run(cmd, cwd=ROOT, capture_output=True,
                                  text=True, timeout=900, env=env)
            return (done.stdout or "") + (done.stderr or "")
        except subprocess.SubprocessError as exc:      # never abort the matrix
            return f"runner error: {exc!r}"
    return run


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--y", default="ws://127.0.0.1:8002",
                        help="Middle Y dashboard/test URI (default: %(default)s)")
    parser.add_argument("--plan", action="append", default=[],
                        help="plan file; repeat the flag for a matrix")
    parser.add_argument("--repeat", type=int, default=3,
                        help="repeats per plan, run round-robin (default: 3)")
    parser.add_argument("--gap", type=float, default=3.0,
                        help="seconds before each run (default: 3)")
    parser.add_argument("--retries", type=int, default=2,
                        help="retries for the 'no End Z is connected' race")
    parser.add_argument("--x-host", default="",
                        help="Cloud X address Y dials (for the link probe)")
    parser.add_argument("--x-port", type=int, default=8001)
    parser.add_argument("--baseline", default="all_cloud",
                        help="placement used for the deltas (default: all_cloud)")
    parser.add_argument("--min-z-fps", type=float, default=cmp.MIN_Z_FPS)
    parser.add_argument("--require-valid", action="store_true",
                        help="exit 3 if any comparison row is invalid")
    parser.add_argument("--aggregate", action="store_true",
                        help="one table row per configuration (n/median/min/max)")
    parser.add_argument("--png", default=None,
                        help="aggregate figure path (implies --aggregate)")
    parser.add_argument("--out", default=None, help="markdown table path")
    parser.add_argument("--csv", default=None, help="CSV table path")
    parser.add_argument("--manifest", default=None,
                        help="session manifest JSON (default: next to --out)")
    parser.add_argument("--no-probe", action="store_true",
                        help="skip the TCP link probe")
    parser.add_argument("--notify-interval", type=float, default=300.0,
                        help="seconds between Discord progress updates "
                             "(0 disables periodic; default: 300)")
    parser.add_argument("--no-notify", action="store_true",
                        help="disable Discord webhook notifications")
    parser.add_argument("--drain-rtt-ms", type=float, default=0.0,
                        help="wait until Y reports X<->Y RTT <= ms before "
                             "each run (0 disables)")
    parser.add_argument("--drain-timeout", type=float, default=90.0,
                        help="max seconds to wait for link drain "
                             "(default: %(default)s)")
    args = parser.parse_args(argv)
    if args.png:
        args.aggregate = True

    if not args.plan:
        parser.error("at least one --plan is required")
    plans = [Path(name) for name in args.plan]
    for plan in plans:
        if not plan.exists():
            parser.error(f"plan not found: {plan}")

    items = camp.cells(plans, args.repeat)
    print(f"matrix: {len(plans)} plan(s) x {args.repeat} repeat(s) = "
          f"{len(items)} run(s)", flush=True)
    label = Path(args.out).stem if args.out else "matrix"
    notifier = notify_mod.ProgressNotifier(
        label, len(items), interval_s=args.notify_interval,
        url="" if args.no_notify else None)
    notifier.start()
    counts = {"done": 0, "ok": 0, "fail": 0}
    started = time.strftime("%Y-%m-%dT%H:%M:%S")

    upcoming = [next_test_label(plan_path, repeat) for plan_path, repeat in items]
    cell_index = [0]

    def progress(plan, repeat, attempt, note):
        print(f"  [{camp.plan_name(plan)} #{repeat}] try {attempt}: {note}",
              flush=True)
        if note != "retrying after Z reconnect":
            counts["done"] += 1
            cell_index[0] += 1
            if note == "FAILED":
                counts["fail"] += 1
            else:
                counts["ok"] += 1
            notifier.cell_done(counts["done"], counts["ok"], counts["fail"],
                               camp.plan_name(plan), repeat, note)

    drain_hook = None
    if args.drain_rtt_ms > 0:
        def drain_hook(plan, repeat, attempt):
            drained, elapsed, last_rtt = wait_for_link_drain(
                args.y, args.drain_rtt_ms, args.drain_timeout)
            if not drained or elapsed >= 1.0:
                status = "ok" if drained else "timeout"
                print(f"  [drain] {camp.plan_name(plan)} #{repeat}: "
                      f"{status} after {elapsed:.1f}s (rtt={last_rtt})",
                      flush=True)

    def before_cell(plan, repeat, attempt):
        idx = cell_index[0] + 1
        label = upcoming[idx] if idx < len(upcoming) else "done"
        send_next_test(args.y, label)
        if drain_hook is not None:
            drain_hook(plan, repeat, attempt)

    try:
        cells = camp.run_cells(items, make_runner(args.y), time.sleep,
                               gap_s=args.gap, retries=args.retries,
                               on_progress=progress, before_cell=before_cell)
    finally:
        send_next_test(args.y, "")
    finished = time.strftime("%Y-%m-%dT%H:%M:%S")

    ids = [cell["report"] for cell in cells if cell["report"]]
    rows, reports = [], []
    if ids:
        reports = [report_mod.load(ROOT / "logs" / "reports", rid)
                   for rid in ids]
        rows = cmp.compare(reports, baseline=args.baseline,
                           min_z_fps=args.min_z_fps,
                           aggregate_runs=args.aggregate)
        print("")
        print(cmp.markdown(rows))

    out = args.out or str(ROOT / "logs" / "reports" / "comparison_campaign.md")
    paths = cmp.write_outputs(rows, out, args.csv) if rows else {}
    if args.png and rows:
        paths["png"] = str(graph_mod.bars_png(
            rows, args.png, heading="e2e median per configuration "
                                    "(whiskers = run min/max)"))
    manifest_path = args.manifest or str(Path(out).with_suffix(".manifest.json"))
    link = ({} if args.no_probe or not args.x_host
            else link_probe(args.x_host, args.x_port))
    data = camp.manifest(
        cells, started=started, finished=finished,
        commit=_git("rev-parse", "--short", "HEAD"),
        branch=_git("rev-parse", "--abbrev-ref", "HEAD"),
        host=os.environ.get("COMPUTERNAME", ""),
        y_uri=args.y,
        x_uri=(f"ws://{args.x_host}:{args.x_port}" if args.x_host else ""),
        video={key: os.environ[key] for key in
               ("FYP_VIDEO_SIZE", "FYP_VIDEO_FPS") if os.environ.get(key)},
        link=link, repeat=args.repeat, gap_s=args.gap,
        comparison=paths.get("markdown"),
        extra={"video_observed": camp.observed_video(reports),
               "drain_rtt_ms": args.drain_rtt_ms})
    data["plans"] = [str(plan) for plan in plans]
    camp.write_manifest(manifest_path, data)

    print("")
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    print(f"manifest: {manifest_path}")
    failed = [cell for cell in cells if not cell["ok"]]
    invalid = [row for row in rows if not row.get("valid")]
    if failed:
        print(f"failed cells: {len(failed)} of {len(cells)}", file=sys.stderr)
        for cell in failed:
            print(f"  {cell['plan']} #{cell['repeat']}: {cell['note']}",
                  file=sys.stderr)
    if invalid:
        print(f"invalid rows: {len(invalid)} of {len(rows)}", file=sys.stderr)
        for row in invalid:
            print(f"  {row.get('id')}: {row.get('invalid_reason')}",
                  file=sys.stderr)
    # WS6: a cell that ran fewer times than asked is a silent shortfall - on
    # 2026-12-07 seven of twenty runs were refused with "a test is already running"
    # (a dashboard pause held the runner) and every cell still reported ok because
    # it had at least one report. A short cell is not a measurement of the cell.
    short = []
    for plan in plans:
        stem = pathlib.Path(plan).stem
        got = [cell for cell in cells if cell["plan"] == stem]
        if len(got) < args.repeat:
            short.append((stem, len(got)))
    if short:
        print(f"short cells: {len(short)} plan(s) ran fewer than {args.repeat} times",
              file=sys.stderr)
        for stem, got in short:
            print(f"  {stem}: {got} of {args.repeat}", file=sys.stderr)
    busy = [cell for cell in cells
            if "already running" in (cell.get("note") or "")]
    if busy:
        print(f"busy sessions: {len(busy)} attempt(s) found a test already running "
              f"(a dashboard panel can pause a test and hold the runner out)",
              file=sys.stderr)
    notifier.finish(len(cells) - len(failed), len(failed), len(invalid))
    if failed:
        return 2
    if short:
        return 4
    if invalid and args.require_valid:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
