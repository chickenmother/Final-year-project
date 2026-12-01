"""Local-on-Z floor: the game running entirely on one machine, no network.

This is the baseline every remote configuration is compared against — "All Edge
costs +X ms over local play".  It uses the same ``Game``, seed, workload and
input pattern as the networked runs (``common.inputs.pattern_keys``), renders at
the same size, and writes an ordinary report folder with
``environment.placement = "local"`` so ``tools/compare_reports.py`` prints it in
the same table.

What it measures, per tick:
  * ``tick``    — ``Game.step`` (A+B+C) on one core
  * ``render``  — ``render_surface``
  * ``present`` — blit + ``display.flip``
  * ``e2e_raw`` — tick start to flip return: the local input→display latency

Run it on the machine you want a floor for (normally End Z's laptop):

    python tools/local_bench.py --window --workload medium --duration 20

``--headless`` uses SDL's dummy driver (no window) for CI; those numbers are a
lower bound on display cost, so quote windowed runs.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import report as report_mod      # noqa: E402
from common.inputs import pattern_keys       # noqa: E402
from common.testplan import TestPlan         # noqa: E402
from common.win import hires_timer           # noqa: E402


def measure(game, screen, pygame, size, warmup_s, duration_s, pattern,
            sample_hz=5.0):
    """Step/render/present the game locally; return ``(samples, events)``."""
    samples, events = [], []
    sample_every = 1.0 / max(0.5, sample_hz)
    t_start = time.monotonic()
    t_measure = t_start + warmup_s
    t_end = t_measure + duration_s
    next_sample = t_measure

    while True:
        now = time.monotonic()
        if now >= t_end or game.game_over:
            break
        t0 = time.perf_counter()
        game.step(pattern_keys(pattern, max(0.0, now - t_measure)))
        t1 = time.perf_counter()
        surface = game.render_surface(size, smooth=False)
        t2 = time.perf_counter()
        screen.blit(surface, (0, 0))
        pygame.display.flip()
        t3 = time.perf_counter()

        if now >= next_sample:
            if now >= t_measure:                  # warm-up frames are not data
                samples.append({
                    "t": round(now - t_measure, 2),
                    "mode": "local", "mode_override": None,
                    "tick": game.tick, "paused": False,
                    "e2e": round((t3 - t0) * 1000, 2),
                    "e2e_raw": round((t3 - t0) * 1000, 2),
                    "x_fps": 0.0, "y_fps": 0.0, "z_fps": 0.0,
                    "rtt": 0.0, "rtt_zy": 0.0, "delay": 0.0,
                    "tick_ms": round((t1 - t0) * 1000, 2),
                    "render_ms": round((t2 - t1) * 1000, 2),
                    "present_ms": round((t3 - t2) * 1000, 2),
                })
            next_sample += sample_every
        budget = 1.0 / 60.0 - (time.perf_counter() - t0)
        if budget > 0:
            time.sleep(budget)
    return samples, events


def fill_rates(samples, duration_s):
    """Fill ``z_fps``/``ticks_per_s`` from the ticks executed *in the window*.

    Uses the first and last sample rather than the absolute tick, because the
    warm-up already advanced the counter (dividing by the window alone used to
    report ~72/s for a 60 Hz loop).
    """
    if len(samples) < 2:
        return samples
    dt = samples[-1]["t"] - samples[0]["t"]
    dtick = samples[-1].get("tick", 0) - samples[0].get("tick", 0)
    rate = round(dtick / dt, 1) if dt > 0 else 0.0
    for sample in samples:
        sample["z_fps"] = rate
        sample["ticks_per_s"] = rate
    return samples


def run(args):
    import pygame
    from game.simulation import Game
    from game.settings import (SAFE_TEST_CONFIG, load_config, merge_config,
                               normalize_config)

    hires_timer()          # 1 ms sleep granularity, same as z_client
    pygame.init()
    size = tuple(int(v) for v in args.size.lower().split("x"))
    if args.headless:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    screen = pygame.display.set_mode(size)
    pygame.display.set_caption("Z floor - local play")
    # Same safe overlay the test runner applies, so the match cannot end early
    # (FYP_LOCAL_RAW=1 restores normal damage, e.g. to see the unclamped floor).
    config = load_config()
    if os.environ.get("FYP_LOCAL_RAW") != "1":
        config = normalize_config(merge_config(config, SAFE_TEST_CONFIG))
    game = Game(args.workload, seed=args.seed, config=config)
    started = time.time()
    samples, events = measure(game, screen, pygame, size, args.warmup,
                              args.duration, args.pattern)
    finished = time.time()
    fill_rates(samples, args.duration)
    pygame.quit()

    # The machine (and mode) belong in the name: two floors from two machines -
    # or windowed vs headless - must not aggregate into one row, because
    # compare groups by plan + placement + chain, not by report id.
    host = os.environ.get("COMPUTERNAME") or "this host"
    plan = TestPlan(name=f"local floor on {host} ({args.workload}, {args.size}, "
                         f"{args.pattern}{', headless' if args.headless else ''})",
                    warmup_s=args.warmup, duration_s=args.duration,
                    seed=args.seed, workload=args.workload, mode="auto",
                    video_preset="current", placement="legacy",
                    input_pattern=args.pattern, events=[])
    environment = {
        "placement": "local",              # the compare tool reads this
        "placement_applied": True,
        "mode_final": "Z",
        "reason": f"local play on {os.environ.get('COMPUTERNAME', 'this host')}",
        "task_stats": {}, "offload": {},
        "video_applied": {"size": list(size), "fps": 60,
                          "encoder": "none (local)"},
        "ticks_per_s": samples[-1].get("ticks_per_s") if samples else None,
        "tick_backwards": 0, "chain_timeouts": 0,
    }
    report = report_mod.build(plan, started, finished, samples, events,
                              environment=environment)
    paths = report_mod.write(ROOT / "logs" / "reports", report)
    summary = report.get("summary") or {}
    print(f"local floor {report['id']}: "
          f"ticks/s={(samples[-1].get('ticks_per_s') if samples else 0)} "
          f"e2e p50={(summary.get('e2e_raw') or {}).get('p50')} ms "
          f"p90={(summary.get('e2e_raw') or {}).get('p90')} ms")
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workload", default="medium",
                        choices=("light", "medium", "heavy"))
    parser.add_argument("--duration", type=float, default=20.0)
    parser.add_argument("--warmup", type=float, default=3.0)
    parser.add_argument("--pattern", default="strafe")
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--size", default="1280x720",
                        help="render size (default: %(default)s)")
    parser.add_argument("--headless", action="store_true",
                        help="SDL dummy driver (CI); quote windowed runs, not these")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
