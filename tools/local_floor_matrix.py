"""Run the local-on-Z floor matrix and archive the reports.

The results document opens with a baseline block: the game running on one
machine, no network, no codec. Producing it by hand is nine configurations times
three repeats, and the two easy mistakes are forgetting the raster load and
forgetting that a 30 Hz local cell halves the *draw* rate, not the simulation.

    python tools/local_floor_matrix.py            # 720p60 + 1080p60 + 1080p30 draw, x3
    python tools/local_floor_matrix.py --dry-run  # print the matrix, run nothing
    python tools/local_floor_matrix.py --no-1080p # small panel: 720p60 only
    python tools/local_floor_matrix.py --push     # archive, then git commit + push

Every configuration runs as its own process, so each starts from a clean
interpreter and a fresh window. The 1080p half is skipped unless the desktop can
show 1920x1080: a downscaled window would measure the downscale, not the render.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BENCH = ROOT / "tools" / "local_bench.py"
REPORTS = ROOT / "logs" / "reports"
DEFAULT_ARCHIVE = ROOT / "docs" / "reports" / "local_floor_on_z"

# The load axis the grid uses: medium and heavy draw once, "stress" draws the
# scene 32 times at the same positions (only raster cost scales).
LOADS = (("medium", 1), ("heavy", 1), ("medium", 32))
# GPU A/B shader quality mapping aligned with tools/plans/gpu_*.json overdraw tiers.
GPU_OVERDRAW = {"low": 1, "medium": 1, "high": 16, "ultra": 32, "stress": 64}
GPU_DEFAULT_QUALITIES = ("low", "high", "ultra", "stress")
# A local run has no stream rate, so its 30 Hz cell halves the DRAW rate and
# leaves the simulation at 60 Hz - the closest local analogue of a 30 Hz stream.
DRAW_RATES = (1, 2)
SUMMARY = re.compile(
    r"local floor (?P<id>\S+):.*?draw/s=(?P<draw>[\d.]+).*?ticks/s=(?P<ticks>[\d.]+)"
    r".*?render p50=(?P<render>[\d.]+|\S+) ms.*?e2e p50=(?P<e2e>[\d.]+|\S+) ms"
    r".*?p90=(?P<p90>[\d.]+|\S+) ms")


def default_archive_path(renderer="cpu", host=None):
    """Archive folder for CPU baseline or per-host GPU local runs."""
    if str(renderer or "cpu").strip().lower() != "gpu":
        return DEFAULT_ARCHIVE
    raw_host = host or os.environ.get("COMPUTERNAME") or "host"
    slug = re.sub(r"[^a-z0-9_-]+", "_", raw_host.strip().lower()).strip("_") or "host"
    return ROOT / "docs" / "reports" / f"local_gpu_on_{slug}"


def current_git_branch(cwd=ROOT):
    """Active git branch name, falling back to ``dev`` if unavailable."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(cwd), capture_output=True, text=True, check=False,
        )
        branch = (res.stdout or "").strip()
        if res.returncode == 0 and branch and branch != "HEAD":
            return branch
    except Exception:
        pass
    return "dev"


def build_configs(repeats=3, include_1080p=True):
    """The matrix in run order: repeat, then size, then draw rate, then load."""
    configs = []
    for _ in range(max(1, int(repeats))):
        for workload, overdraw in LOADS:
            configs.append(("1280x720", workload, overdraw, 1))
        if include_1080p:
            for present_every in DRAW_RATES:
                for workload, overdraw in LOADS:
                    configs.append(("1920x1080", workload, overdraw, present_every))
    return configs


def build_gpu_configs(repeats=1, include_1080p=True, include_720p=False, qualities=GPU_DEFAULT_QUALITIES):
    """Build GPU local floor tuples: ``(size, workload, overdraw, present_every, renderer, quality)``."""
    sizes = []
    if include_1080p:
        sizes.append("1920x1080")
    if include_720p or not include_1080p:
        sizes.append("1280x720")
    configs = []
    for _ in range(max(1, int(repeats))):
        for size in sizes:
            for quality in qualities:
                q = str(quality).strip().lower()
                if q not in GPU_OVERDRAW:
                    continue
                configs.append((size, "medium", GPU_OVERDRAW[q], 1, "gpu", q))
    return configs


def bench_args(config, duration=20.0, warmup=3.0):
    """The command line for one configuration (only the flags that apply)."""
    if len(config) >= 6:
        size, workload, overdraw, present_every, renderer, quality = config[:6]
    else:
        size, workload, overdraw, present_every = config
        renderer, quality = "cpu", None
    args = ["--workload", workload, "--duration", str(duration),
            "--warmup", str(warmup), "--size", size]
    if overdraw > 1:
        args += ["--overdraw", str(overdraw)]
    if present_every > 1:
        args += ["--present-every", str(present_every)]
    if renderer == "gpu":
        args += ["--renderer", "gpu"]
        if quality:
            args += ["--quality", str(quality)]
    return args


def parse_summary(text):
    """Pull the bench's own summary line into a dict, or {} if it did not run."""
    match = SUMMARY.search(text or "")
    return match.groupdict() if match else {}


def desktop_can_show(width, height):
    """Whether the panel can show that many pixels (no window, no downscale)."""
    try:
        # importing pygame prints its banner; this is a data tool, not a game
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from common.win import dpi_aware
        dpi_aware()
        import pygame
        pygame.init()
        sizes = pygame.display.get_desktop_sizes()
        pygame.quit()
    except Exception:                     # no pygame, no display: do not guess
        return False
    return any(int(w) >= width and int(h) >= height for w, h in (sizes or []))


def report_dirs():
    """The report folders that exist right now (to find this session's runs)."""
    if not REPORTS.is_dir():
        return set()
    return {path.name for path in REPORTS.iterdir() if path.is_dir()}


def archive(ids, dest):
    """Copy the report folders this session produced into the dataset."""
    runs = pathlib.Path(dest) / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    copied = []
    for rid in ids:
        source = REPORTS / rid
        if not source.is_dir():
            continue
        target = runs / rid
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
        copied.append(rid)
    return copied


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--duration", type=float, default=20.0)
    parser.add_argument("--warmup", type=float, default=3.0)
    parser.add_argument("--renderer", choices=("cpu", "gpu"), default="cpu")
    parser.add_argument("--qualities", default="low,high,ultra,stress",
                        help="comma-separated GPU qualities when --renderer gpu")
    parser.add_argument("--include-720p", action="store_true",
                        help="also run 1280x720 alongside 1920x1080 when --renderer gpu")
    parser.add_argument("--archive", default=None)
    panel = parser.add_mutually_exclusive_group()
    panel.add_argument("--include-1080p", action="store_true",
                       help="run the 1080p rows even if the panel looks too small")
    panel.add_argument("--no-1080p", action="store_true",
                       help="720p60 only: a downscaled window is not a render")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the command lines and stop")
    parser.add_argument("--push", action="store_true",
                        help="git add/commit/push the archive when the runs finish")
    parser.add_argument("--branch", default=None,
                        help="git push target branch (default: current branch)")
    args = parser.parse_args(argv)

    archive_dir = args.archive or str(default_archive_path(args.renderer))
    include = True
    if args.no_1080p:
        include = False
    elif not args.include_1080p and not desktop_can_show(1920, 1080):
        include = False
        print("1080p rows skipped: this desktop cannot show 1920x1080 "
              "(quote a render, not a downscale). Override with --include-1080p.")

    if args.renderer == "gpu":
        quals = tuple(q.strip().lower() for q in args.qualities.split(",") if q.strip())
        configs = build_gpu_configs(args.repeats, include, args.include_720p, quals)
        per_repeat = max(1, len(configs) // max(1, args.repeats))
        print(f"{len(configs)} GPU runs: {args.repeats} x {per_repeat} configurations")
    else:
        configs = build_configs(args.repeats, include)
        print(f"{len(configs)} runs: {args.repeats} x "
              f"{'9' if include else '3'} configurations")
    if args.dry_run:
        for config in configs:
            print("  tools/local_bench.py "
                  + " ".join(bench_args(config, args.duration, args.warmup)))
        return 0

    before, rows, failures = report_dirs(), [], []
    for index, config in enumerate(configs, 1):
        if len(config) >= 6:
            size, workload, overdraw, present_every, renderer, quality = config[:6]
            label = f"{index}/{len(configs)} {size} {workload} GPU {quality} (x{overdraw})"
        else:
            size, workload, overdraw, present_every = config
            label = (f"{index}/{len(configs)} {size} {workload} raster x{overdraw}"
                     + (" draw 30 Hz" if present_every > 1 else ""))
        print(f"\n=== {label}")
        command = ([sys.executable, str(BENCH)]
                   + bench_args(config, args.duration, args.warmup))
        done = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True)
        output = (done.stdout or "") + (done.stderr or "")
        summary = parse_summary(output)
        for line in output.splitlines():
            if line.startswith("local floor: GPU "):
                print("   ", line)
        if done.returncode != 0 or not summary:
            lines = [ln for ln in output.strip().splitlines() if ln.strip()]
            tail_lines = lines[-3:] if lines else ["no output"]
            failures.append((label, done.returncode, tail_lines[-1]))
            for ln in tail_lines:
                print("    FAILED:", ln)
            continue
        rows.append((label, summary))
        print(f"    draw/s={summary['draw']} ticks/s={summary['ticks']} "
              f"render p50={summary['render']} ms e2e p50={summary['e2e']} ms")

    print("\n| run | draw/s | ticks/s | render p50 (ms) | e2e p50 (ms) | p90 (ms) |")
    print("|---|---|---|---|---|---|")
    for label, summary in rows:
        print(f"| {label} | {summary['draw']} | {summary['ticks']} | "
              f"{summary['render']} | {summary['e2e']} | {summary['p90']} |")

    new_ids = sorted(report_dirs() - before)
    copied = archive(new_ids, archive_dir) if new_ids else []
    print(f"\narchived {len(copied)} report folder(s) to {archive_dir}")

    if failures:
        print(f"{len(failures)} run(s) failed:")
        for label, code, tail in failures:
            print(f"  {label} (exit {code}): {tail}")
        return 1

    if copied:
        try:                       # a custom --archive may live outside the repo
            where = pathlib.Path(archive_dir).relative_to(ROOT)
        except ValueError:
            where = pathlib.Path(archive_dir)
        branch = args.branch or current_git_branch()
        host = os.environ.get("COMPUTERNAME") or "host"
        msg = (f"Add local GPU floor measured on {host}"
               if args.renderer == "gpu" else "Local floor measured on End Z")
        if args.push:
            for command in (["git", "add", str(where)],
                            ["git", "commit", "-m", msg],
                            ["git", "push", "origin", branch]):
                print("$ " + " ".join(command))
                subprocess.run(command, cwd=str(ROOT), check=False)
        else:
            print(f'next: git add {where} && '
                  f'git commit -m "{msg}" && git push origin {branch}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
