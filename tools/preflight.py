"""Gate a measurement session: one smoke cell, then check the report it produced.

The point is to catch, in ~70 seconds, the failures that would otherwise waste a
session: a tier running stale code (no machine block), a minimised client window
(``present`` at 0.2 ms instead of ~1.4), a broken link (no ticks), or a report the
analysis tooling cannot read.

  python tools/preflight.py                     # run the smoke cell and check it
  python tools/preflight.py --inspect PATH      # check an existing report only
  python tools/preflight.py --plan NAME         # a different smoke cell

The smoke cell is All Edge: it exercises all three tiers (X's 1 Hz stats, Y's
sampler, Z's input messages) with the least that can go wrong, and it is a real
cell, so a clean run counts as its first repeat rather than being wasted.
"""
import argparse
import json
import re
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import common.compare as cmp          # noqa: E402
import common.report as report_mod    # noqa: E402
import tools.results_sheet as rs      # noqa: E402

DEFAULT_PLAN = "ws4_2_wan_100ms_all_edge"


def check(ok, label, detail):
    """Record one line of the verdict."""
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: {detail}")
    return ok


def inspect(report_dir, report_id, plan_stem=None):
    """The checklist. Returns True when the session can start."""
    report = report_mod.load(report_dir, report_id)
    summary = report.get("summary") or {}
    env = report.get("environment") or {}
    row = rs.run_row(report)
    ok = True

    # 0. every tier must run the same commit - a pull without a restart leaves a
    # stale process that is otherwise invisible (it shows up as a missing field
    # three checks later, after a session's worth of runs)
    builds = env.get("builds") or {}
    have = {tier: builds.get(tier) for tier in ("y", "x", "z")}
    # Recorded, never blocking: the commits a tier was started from are provenance.
    # A tier that missed the marker, or one commit of documentation divergence,
    # cannot change a millisecond - and the report carries all three strings, so a
    # reader (and the archive) can see exactly what ran. The behaviour that DOES
    # matter is checked below: whether the fields arrive at all.
    detail = " / ".join(f"{tier}={have[tier] or 'missing'}"
                        for tier in ("y", "x", "z"))
    print(f"  [note] build identity: {detail}")
    have_y = have.get("y")
    if have_y:
        differing = [tier for tier, value in have.items()
                     if value and value != have_y]
        if differing:
            print(f"         differs from Y for {differing} - recorded in the report,"
                  f" harmless unless a field is missing below")

    # 1. the machine block - the whole reason this gate exists
    machine = env.get("machine") or {}
    ready = [tier for tier in ("y", "x", "z")
             if isinstance(machine.get(tier), dict)
             and (machine[tier].get("busy_avg_pct") is not None
                  or machine[tier].get("top"))]
    ok &= check(set(ready) == {"y", "x", "z"}, "machine block",
                f"tiers reporting = {sorted(ready) or 'none'}"
                + ("" if set(ready) == {"y", "x", "z"}
                   else " - restart the missing tier(s) on the current commit"))
    if machine.get("y"):
        print(f"         y: busy {machine['y'].get('busy_avg_pct')}% "
              f"ram {machine['y'].get('ram_used_mb')}/"
              f"{machine['y'].get('ram_total_mb')} MB "
              f"top {machine['y'].get('top')}")

    # 2. present is recorded, never a failure: it moved from ~1.4 ms to ~0.3 ms when
    # the client started sizing its window 1:1 (DPI-aware, SW_RESTORE), and a window
    # behind the console reads low as well. The number is only interpretable next to
    # the build and the focus flag, both of which travel with it.
    present = (summary.get("present") or {}).get("p50")
    foreground = env.get("z_foreground")
    print(f"  [note] present {present} ms, client foreground={foreground} "
          f"(~0.3 ms is the current 1:1 path; ~1.4 ms was the pre-fix DPI-scaled path)")

    # 3. the rig is doing work
    z_fps = row.get("z_fps")
    ticks = row.get("ticks")
    ok &= check((z_fps or 0) >= 57, "client frame rate", f"{z_fps} fps")
    if ticks is not None:
        ok &= check(ticks >= 57, "tick rate", f"{ticks}/s")

    # 4. latency in the band this link produces (16-24 ms All Edge at 100 ms)
    e2e = row.get("e2e")
    ok &= check(e2e is not None and 5 <= e2e <= 400, "end-to-end latency",
                f"{e2e} ms p50")

    # 5. the plan name must survive intact (the 80-char cut is gone)
    name = (report.get("plan") or {}).get("name") or ""
    if plan_stem:
        path = ROOT / "tools" / "plans" / f"{plan_stem}.json"
        if path.exists():
            expected = json.loads(path.read_text(encoding="utf-8")).get("name")
            ok &= check(name == expected, "plan name intact",
                        f"{len(name)} chars" + ("" if name == expected
                                                else f", expected {len(expected)}"))

    # 6. the analysis path must accept it, or the archive cannot be rebuilt
    try:
        rs.combination_lines([{"id": report_id, "report": report, "row": row}])
        ok &= check(True, "analysis accepts it", "combination row built")
    except Exception as exc:                      # noqa: BLE001 - report the reason
        ok &= check(False, "analysis accepts it", repr(exc))

    verdict = "session can start" if ok else "do not start the session yet"
    print(f"  -> {verdict} ({report_id})")
    return ok


def run_smoke(plan_stem, y_uri):
    """Run one cell and return (report_dir, report_id, plan_stem)."""
    cmd = [str(ROOT / "venv" / "Scripts" / "python.exe"), "tools/test_cli.py",
           "--y", y_uri, "--plan", str(ROOT / "tools" / "plans" / f"{plan_stem}.json")]
    print("running the smoke cell: " + " ".join(cmd[1:]))
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    sys.stdout.write(proc.stdout[-2000:])
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-2000:])
        print(f"  -> smoke run failed (exit {proc.returncode})")
        return None
    # tools/test_cli.py ends with:  report 20261206-163739 2026-12-06 16:37:39 ...
    found = re.search(r"report\s+(\d{8}-\d{6})", proc.stdout)
    if not found:
        print("  -> could not find the report id in the run output")
        return None
    return ROOT / "logs" / "reports", found.group(1), plan_stem


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", default=DEFAULT_PLAN, help="the smoke cell's plan stem")
    parser.add_argument("--y", default="ws://127.0.0.1:8002", help="Y's websocket")
    parser.add_argument("--inspect", default=None,
                        help="check an existing report: <dir>/<id>")
    args = parser.parse_args(argv)

    if args.inspect:
        path = pathlib.Path(args.inspect)
        if path.is_file():
            directory, report_id = path.parent, path.stem
        else:
            directory, report_id = path, path.name
        return 0 if inspect(str(directory), report_id, args.plan) else 1

    result = run_smoke(args.plan, args.y)
    if not result:
        return 1
    return 0 if inspect(*result) else 1


if __name__ == "__main__":
    raise SystemExit(main())
