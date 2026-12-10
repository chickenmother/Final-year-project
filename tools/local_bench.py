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

    python tools/local_bench.py --workload medium --duration 20

Windowed is the default (there is no ``--window`` flag); ``--headless`` is
for CI only. The whole baseline matrix is driven by
``tools/local_floor_matrix.py``, which runs these configurations in order.

``--headless`` uses SDL's dummy driver (no window) for CI; those numbers are a
lower bound on display cost, so quote windowed runs.
"""
from __future__ import annotations

import argparse
import os
import statistics
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import report as report_mod      # noqa: E402
from common.machine import MachineSampler     # noqa: E402
from common.resources import ResourceSampler  # noqa: E402
from common.inputs import pattern_keys       # noqa: E402
from common.testplan import TestPlan         # noqa: E402
from common.win import dpi_aware, ensure_visible, hires_timer  # noqa: E402


def resolve_renderer_and_quality(renderer_arg=None, quality_arg=None, overdraw=1):
    """Resolve effective ``(renderer, gpu_tier)`` from CLI flags and ``FYP_*`` env."""
    raw = renderer_arg if renderer_arg is not None else os.environ.get("FYP_RENDERER", "cpu")
    renderer = "gpu" if str(raw or "cpu").strip().lower() == "gpu" else "cpu"
    if renderer != "gpu":
        return "cpu", None
    from game import render_gpu

    tier = render_gpu.gpu_shader_params(quality=quality_arg, overdraw=overdraw)["tier"]
    return "gpu", tier


def build_plan_name(
    host, workload, size_str, draw_hz, overdraw, pattern, headless,
    renderer="cpu", gpu_tier=None,
):
    """Format the local-bench plan name cleanly without colliding CPU vs GPU rows."""
    load_note = f", raster x{overdraw}" if overdraw > 1 else ""
    gpu_note = f", GPU {gpu_tier or 'medium'}" if renderer == "gpu" else ""
    return (
        f"local floor on {host} ({workload}, {size_str}, "
        f"{draw_hz} Hz draw{load_note}{gpu_note}, {pattern}"
        f"{', headless' if headless else ''})"
    )


def _poll_abort(pygame) -> bool:
    """Pump OS events each frame so Windows keeps the window responsive; stop on QUIT/Esc."""
    ev_mod = getattr(pygame, "event", None)
    if ev_mod is None or not hasattr(ev_mod, "get"):
        return False
    quit_type = getattr(pygame, "QUIT", None)
    keydown_type = getattr(pygame, "KEYDOWN", None)
    escape_key = getattr(pygame, "K_ESCAPE", None)
    try:
        for ev in ev_mod.get():
            if ev.type == quit_type:
                return True
            if ev.type == keydown_type and getattr(ev, "key", None) == escape_key:
                return True
    except Exception:
        pass
    return False


def measure(game, screen, pygame, size, warmup_s, duration_s, pattern,
            sample_hz=5.0, present_every=1, resources=None, machine=None):
    """Step/render/present locally; return ``(samples, events, drawn)``.

    ``present_every`` > 1 keeps the simulation at its own 60 Hz and draws only
    every Nth tick. That is the local analogue of a 30 Hz *stream*: the player
    sees half the frames and pays up to a frame period of extra input latency,
    which no streamed row can show because there the stream and the draw rate
    are separate. ``drawn`` counts presented frames in the measured window, so
    the reported fps is what the player saw, not what the loop ticked.
    """
    samples, events = [], []
    sample_every = 1.0 / max(0.5, sample_hz)
    t_start = time.monotonic()
    t_measure = t_start + warmup_s
    t_end = t_measure + duration_s
    next_sample = t_measure
    every = max(1, int(present_every))
    drawn = 0
    # A sample can land on a tick that drew nothing; it repeats the most recent
    # drawn frame rather than inventing a zero-latency one.
    last = {"e2e": 0.0, "tick_ms": 0.0, "render_ms": 0.0, "present_ms": 0.0}

    while True:
        if _poll_abort(pygame):
            break
        now = time.monotonic()
        if now >= t_end or game.game_over:
            break
        t0 = time.perf_counter()
        game.step(pattern_keys(pattern, max(0.0, now - t_measure)))
        t1 = time.perf_counter()
        if every == 1 or game.tick % every == 0:
            surface = game.render_surface(size, smooth=False)
            t2 = time.perf_counter()
            screen.blit(surface, (0, 0))
            pygame.display.flip()
            t3 = time.perf_counter()
            if now >= t_measure:
                drawn += 1
            last = {"e2e": round((t3 - t0) * 1000, 2),
                    "tick_ms": round((t1 - t0) * 1000, 2),
                    "render_ms": round((t2 - t1) * 1000, 2),
                    "present_ms": round((t3 - t2) * 1000, 2)}

        if now >= next_sample:
            if now >= t_measure:                  # warm-up frames are not data
                # The local floor renders, ticks and presents on one box, so its
                # CPU is the whole cost: recorded as cpu_z (cores) exactly as the
                # grid's client rows are, so the same column means the same thing.
                view = resources.sample() if resources is not None else {}
                if machine is not None:
                    machine.sample()
                samples.append({
                    "cpu_z": view.get("cpu_avg"),
                    "rss_z": view.get("rss_mb"),
                    "cpu_x": 0.0, "cpu_y": 0.0,
                    "t": round(now - t_measure, 2),
                    "mode": "local", "mode_override": None,
                    "tick": game.tick, "paused": False,
                    "e2e": last["e2e"],
                    "e2e_raw": last["e2e"],
                    "x_fps": 0.0, "y_fps": 0.0, "z_fps": 0.0,
                    "rtt": 0.0, "rtt_zy": 0.0, "delay": 0.0,
                    "tick_ms": last["tick_ms"],
                    "render_ms": last["render_ms"],
                    "present_ms": last["present_ms"],
                })
            next_sample += sample_every
        budget = 1.0 / 60.0 - (time.perf_counter() - t0)
        if budget > 0:
            time.sleep(budget)
    return samples, events, drawn


def fill_rates(samples, duration_s, drawn=None):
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
    # With --present-every the loop still ticks at 60 Hz but the player sees
    # fewer frames; z_fps is always what was presented (see measure).
    drawn_rate = (round(drawn / duration_s, 1)
                  if (drawn is not None and duration_s > 0) else rate)
    for sample in samples:
        sample["z_fps"] = drawn_rate
        sample["ticks_per_s"] = rate
    return samples


def run(args):
    size = tuple(int(v) for v in args.size.lower().split("x"))
    renderer, gpu_tier = resolve_renderer_and_quality(
        getattr(args, "renderer", None), getattr(args, "quality", None), args.overdraw
    )
    hires_timer()          # 1 ms sleep granularity, same as z_client
    if args.headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    else:
        if os.environ.get("SDL_VIDEODRIVER") == "dummy":
            os.environ.pop("SDL_VIDEODRIVER", None)
        dpi_aware()

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame

    pygame.init()
    screen = pygame.display.set_mode(size)
    label = f"GPU {gpu_tier}" if renderer == "gpu" else "CPU"
    pygame.display.set_caption(f"Z floor - local play [{label}] {args.size} ({args.workload})")
    if not args.headless:
        ensure_visible()
        _poll_abort(pygame)

    from game import render as render_mod
    from game import render_gpu
    from game.simulation import Game
    from game.settings import (SAFE_TEST_CONFIG, load_config, merge_config,
                               normalize_config)

    # Same safe overlay the test runner applies, so the match cannot end early
    # (FYP_LOCAL_RAW=1 restores normal damage, e.g. to see the unclamped floor).
    config = load_config()
    if os.environ.get("FYP_LOCAL_RAW") != "1":
        config = normalize_config(merge_config(config, SAFE_TEST_CONFIG))
    # The load axis, applied with the same call X and Y use, so a local x32 row
    # is comparable with the grid's x32 rows rather than merely similar.
    overdraw = 1
    if args.overdraw > 1:
        try:
            overdraw = int(render_mod.set_overdraw(args.overdraw))
            print(f"local floor: render overdraw x{overdraw}")
        except Exception as exc:               # never lose the floor to the knob
            print(f"local floor: overdraw not applied ({exc!r})")

    prev_quality = os.environ.get("FYP_GPU_QUALITY")
    gl_renderer = None
    gl_backend = None
    render_mod.set_renderer(renderer)
    if renderer == "gpu":
        if getattr(args, "quality", None):
            os.environ["FYP_GPU_QUALITY"] = str(args.quality)
        try:
            info = render_gpu.renderer_info()
            gl_renderer = info.get("renderer")
            gl_backend = info.get("backend")
            if not gl_renderer:
                raise RuntimeError("empty GL_RENDERER returned")
            print(f"local floor: GPU {gpu_tier} ({gl_renderer}, {gl_backend or 'gl'})")
        except Exception as exc:
            print(f"ERROR: GPU renderer failed to initialize: {exc!r}", file=sys.stderr)
            render_mod.set_renderer("cpu")
            if prev_quality is None:
                os.environ.pop("FYP_GPU_QUALITY", None)
            else:
                os.environ["FYP_GPU_QUALITY"] = prev_quality
            render_gpu.reset_renderer()
            pygame.quit()
            return 1

    game = Game(args.workload, seed=args.seed, config=config)
    resources = ResourceSampler()
    machine = MachineSampler()
    started = time.time()
    try:
        samples, events, drawn = measure(game, screen, pygame, size, args.warmup,
                                         args.duration, args.pattern,
                                         present_every=args.present_every,
                                         resources=resources, machine=machine)
    finally:
        finished = time.time()
        render_mod.set_renderer("cpu")
        if prev_quality is None:
            os.environ.pop("FYP_GPU_QUALITY", None)
        else:
            os.environ["FYP_GPU_QUALITY"] = prev_quality
        if renderer == "gpu":
            render_gpu.reset_renderer()
        pygame.quit()

    fill_rates(samples, args.duration, drawn=drawn)
    draw_hz = max(1, round(60 / max(1, int(args.present_every))))
    render_ms = [s["render_ms"] for s in samples if s.get("render_ms") is not None]
    render_stats = ({"n": len(render_ms),
                     "p50": round(statistics.median(render_ms), 2)}
                    if render_ms else {"n": 0, "p50": None})

    # The machine (and mode) belong in the name: two floors from two machines -
    # or windowed vs headless - must not aggregate into one row, because
    # compare groups by plan + placement + chain, not by report id.
    host = os.environ.get("COMPUTERNAME") or "this host"
    plan_name = build_plan_name(
        host, args.workload, args.size, draw_hz, overdraw,
        args.pattern, args.headless, renderer=renderer, gpu_tier=gpu_tier,
    )
    plan = TestPlan(name=plan_name,
                    warmup_s=args.warmup, duration_s=args.duration,
                    seed=args.seed, workload=args.workload, mode="auto",
                    video_preset="current", placement="legacy",
                    input_pattern=args.pattern, events=[],
                    render_overdraw=overdraw)
    environment = {
        "placement": "local",              # the compare tool reads this
        "placement_applied": True,
        "mode_final": "Z",
        "reason": f"local play on {os.environ.get('COMPUTERNAME', 'this host')}",
        "renderer": renderer,
        # A local run renders on Z, so its render cost goes in Z's slot; the
        # load gate reads whichever tier rendered, and this is also the number
        # the baseline row quotes as "what a frame costs here".
        "task_stats": {"render": {"Z": dict(render_stats)}}, "offload": {},
        # Same shapes the grid runs use, so a reader can compare "who pays" on
        # this box with the client's share of a streamed row.
        "resources": {"z": resources.summary()},
        "machine": {"z": machine.summary()},
        "render_overdraw": overdraw,
        "client_overdraw": overdraw,
        # fps here is the DRAW rate: local play has no stream rate, and the
        # table's "fps" column means what the player saw in every row.
        "video_applied": {"size": list(size), "fps": draw_hz,
                          "encoder": "none (local)"},
        "ticks_per_s": samples[-1].get("ticks_per_s") if samples else None,
        "tick_backwards": 0, "chain_timeouts": 0,
    }
    if renderer == "gpu":
        environment["gpu_quality"] = gpu_tier
        if gl_renderer:
            environment["gl_renderer"] = gl_renderer
        if gl_backend:
            environment["gl_backend"] = gl_backend
    report = report_mod.build(plan, started, finished, samples, events,
                              environment=environment)
    paths = report_mod.write(ROOT / "logs" / "reports", report)
    summary = report.get("summary") or {}
    print(f"local floor {report['id']}: "
          f"draw/s={(samples[-1].get('z_fps') if samples else 0)} "
          f"ticks/s={(samples[-1].get('ticks_per_s') if samples else 0)} "
          f"render p50={(render_stats.get('p50'))} ms "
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
    parser.add_argument("--overdraw", type=int, default=1,
                        help="draw the scene N times per frame: the stress axis "
                             "(default 1)")
    parser.add_argument("--present-every", type=int, default=1, dest="present_every",
                        help="draw every Nth tick; 2 = 30 Hz presented from a "
                             "60 Hz simulation (default 1)")
    parser.add_argument("--renderer", choices=("cpu", "gpu"), default=None,
                        help="renderer backend (default: FYP_RENDERER or cpu)")
    parser.add_argument("--quality", choices=("low", "medium", "high", "ultra", "stress"), default=None,
                        help="GPU shader quality tier when --renderer gpu (default: FYP_GPU_QUALITY)")
    parser.add_argument("--headless", action="store_true",
                        help="SDL dummy driver (CI); quote windowed runs, not these")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
