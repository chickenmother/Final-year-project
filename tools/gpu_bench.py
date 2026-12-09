"""Local GPU Hybrid 2A+2B benchmark and preview PNG generator.

Usage::
    .\\venv\\Scripts\\python.exe tools\\gpu_bench.py --encode --out logs\\gpu_preview.png
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from game import render_gpu
from game.simulation import Game


def _parse_size(raw: str) -> tuple[int, int]:
    w, h = str(raw).lower().split("x")
    return max(1, int(w)), max(1, int(h))


def _build_combat_game(ticks: int = 120) -> Game:
    """Advance a deterministic ``Game("medium")`` into an active combat scene."""
    game = Game("medium", seed=12345)
    for t in range(ticks):
        keys = {" "} if t % 3 == 0 else set()
        if t % 40 < 20:
            keys.add("d")
        else:
            keys.add("a")
        if t % 30 < 15:
            keys.add("w")
        else:
            keys.add("s")
        game.step(keys)
    return game


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((pct / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def bench_quality(
    game: Game,
    size: tuple[int, int],
    quality: str,
    warmup: int,
    frames: int,
):
    """Benchmark ``render_gpu_surface`` for one quality tier; returns ``(stats_dict, last_surface)``."""
    params = render_gpu.gpu_shader_params(quality=quality, overdraw=1)
    for _ in range(max(1, warmup)):
        render_gpu.render_gpu_surface(game, size, overdraw=1, quality=quality)

    samples: list[float] = []
    last_surf = None
    for _ in range(max(1, frames)):
        t0 = time.perf_counter()
        last_surf = render_gpu.render_gpu_surface(game, size, overdraw=1, quality=quality)
        samples.append((time.perf_counter() - t0) * 1000.0)

    samples.sort()
    p50 = statistics.median(samples)
    p95 = _percentile(samples, 95.0)
    fps = 1000.0 / p50 if p50 > 0.0 else 0.0
    return {
        "quality": quality,
        "steps": params["steps"],
        "octaves": params["octaves"],
        "shadows": params["shadows"],
        "vol_steps": params["vol_steps"],
        "p50_ms": p50,
        "p95_ms": p95,
        "fps": fps,
    }, last_surf


def bench_encoder(surface, size: tuple[int, int], encoder_name: str, frames: int) -> dict | None:
    """Measure median H.264 ``encode_surface`` time in ms for ``encoder_name``."""
    try:
        from common.video import H264Encoder
    except ImportError:
        return None
    try:
        enc = H264Encoder(size, 60, bitrate=4_000_000, gop=120, encoder=encoder_name)
    except Exception:
        return None
    try:
        for _ in range(5):
            enc.encode_surface(surface)
        times: list[float] = []
        for _ in range(max(1, frames)):
            t0 = time.perf_counter()
            enc.encode_surface(surface)
            times.append((time.perf_counter() - t0) * 1000.0)
        times.sort()
        return {
            "requested": encoder_name,
            "active": enc.name,
            "p50_ms": statistics.median(times),
            "p95_ms": _percentile(times, 95.0),
        }
    finally:
        enc.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark Hybrid 2A+2B ModernGL GPU renderer")
    parser.add_argument("--size", default="1920x1080", help="Render resolution WxH (default 1920x1080)")
    parser.add_argument("--frames", type=int, default=90, help="Measured frames per tier (default 90)")
    parser.add_argument("--warmup", type=int, default=15, help="Warmup frames per tier (default 15)")
    parser.add_argument(
        "--qualities",
        default="low,medium,high,ultra,stress",
        help="Comma-separated quality tiers (default low,medium,high,ultra,stress)",
    )
    parser.add_argument("--encode", action="store_true", help="Also benchmark h264_nvenc vs libx264")
    parser.add_argument(
        "--out",
        default="logs/gpu_preview.png",
        help="Output PNG path for preview frame (default logs/gpu_preview.png; '' to skip)",
    )
    args = parser.parse_args(argv)

    try:
        info = render_gpu.renderer_info()
    except Exception as exc:
        print(f"ERROR: OpenGL 3.3 GPU renderer unavailable ({exc!r}).", file=sys.stderr)
        return 1

    size = _parse_size(args.size)
    qualities = [q.strip().lower() for q in args.qualities.split(",") if q.strip()]
    print(f"GL Backend  : {info.get('backend', 'unknown')}")
    print(f"GL Renderer : {info['renderer']}")
    print(f"GL Version  : {info['version']}")
    print(f"Resolution  : {size[0]}x{size[1]} | Warmup={args.warmup} | Frames={args.frames}\n")
    print(f"{'Quality':<8} {'Steps':>5} {'Oct':>4} {'Shd':>4} {'Vol':>4} {'p50 (ms)':>10} {'p95 (ms)':>10} {'Max FPS':>9}")
    print("-" * 63)

    game = _build_combat_game(120)
    preview_surf = None
    try:
        for q in qualities:
            row, surf = bench_quality(game, size, q, args.warmup, args.frames)
            preview_surf = surf
            print(
                f"{row['quality']:<8} {row['steps']:>5} {row['octaves']:>4} {row['shadows']:>4} "
                f"{row['vol_steps']:>4} {row['p50_ms']:>10.2f} {row['p95_ms']:>10.2f} {row['fps']:>9.1f}"
            )

        if args.encode and preview_surf is not None:
            print("\nH.264 encode_surface (RGB->pix_fmt + encode):")
            for name in ("h264_nvenc", "libx264"):
                res = bench_encoder(preview_surf, size, name, min(60, args.frames))
                if res:
                    print(
                        f"  {res['requested']:<11} -> {res['active']:<11} "
                        f"p50={res['p50_ms']:.2f} ms | p95={res['p95_ms']:.2f} ms"
                    )

        if args.out and preview_surf is not None:
            import pygame

            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            pygame.image.save(preview_surf, str(out_path))
            print(f"\nSaved preview frame -> {os.path.abspath(out_path)}")
    finally:
        render_gpu.reset_renderer()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
