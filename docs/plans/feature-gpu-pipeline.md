# Plan: Opt-in Hybrid 2A+2B GPU Renderer & Async Tuned NVENC Pipeline

**Issue**: #22  
**Branch**: `feature/gpu-pipeline` (branched from `dev` @ `572d8f7`)

## Goal

Add an opt-in GPU-accelerated rendering and video encoding pipeline (`FYP_RENDERER=gpu`, `FYP_GPU_QUALITY`, `FYP_ASYNC_ENCODE=1`, tuned `h264_nvenc`) for controlled before-vs.-after A/B evaluation against the locked CPU Pygame + `libx264` baseline, without changing default behavior, physics/RNG determinism (`selftest.py` hash pinned), or wire/report schemas.

## Files to change

- `requirements.txt` (already staged: `moderngl==5.13.0`)
- `common/config.py`: add `RENDERER`, `GPU_QUALITY`, and `ASYNC_ENCODE` env defaults (`cpu`, `medium`, `False`)
- `game/render_gpu.py` (new): pure uniform-packing/shader-tier helpers + OpenGL 3.30 Hybrid 2A+2B ModernGL renderer (3D ray-marched volumetric space trench backdrop + 3D-lit entities)
- `game/render.py`: add `renderer_mode()` / `set_renderer()` and opt-in GPU dispatch with automatic CPU fallback
- `common/video.py`: add `NVENC_OPTION_PROFILES` (`p1`/`ull`/`zerolatency`/`cbr` -> `p1`/`zerolatency` -> `{}` -> `libx264`)
- `Cloud_X/state.py` & `Cloud_X/video.py`: add opt-in single-worker `ThreadPoolExecutor` encode offload (`FYP_ASYNC_ENCODE=1`) and safe encoder close ordering
- `tools/gpu_bench.py` (new): local GPU/NVENC latency benchmark and PNG preview generator
- `tools/plans/gpu_*.json` (new): focused A/B GPU test plans across `all_cloud`, `offload_ab`, `all_edge`, `client_render`
- `tests/test_gpu_pipeline.py` (new): headless unit tests + real OpenGL 3.3 smoke test
- `README.md`, `docs/References/commands.md`, `sync.txt`: document opt-in GPU/async flags, benchmark tool, and session handoff

## Steps

1. Stage 0: Open Issue #22, write this plan, send Discord `impl-start`.
2. Stage 1: Implement `common/config.py` flags, `game/render_gpu.py`, and `game/render.py` dispatch/fallback; verify `selftest.py` hash & existing tests; commit & push.
3. Stage 2: Tune `h264_nvenc` in `common/video.py` and add opt-in `FYP_ASYNC_ENCODE=1` in `Cloud_X/state.py` + `Cloud_X/video.py`; verify tests; commit & push.
4. Stage 3: Add `tools/gpu_bench.py` and `tools/plans/gpu_*.json`; run `tools\check_plans.py`; commit & push.
5. Stage 4: Write `tests/test_gpu_pipeline.py`, run full verification suite + `tools\gpu_bench.py --encode --out logs\gpu_preview.png`, run isolated `8010-8012` E2E GPU smoke check, update `README.md`, `docs/References/commands.md`, and `sync.txt`, commit & push, send Discord `impl-done`.

## Validation

- `.\venv\Scripts\python.exe -m unittest discover -s tests -v`
- `.\venv\Scripts\python.exe selftest.py` (must preserve `hash 30f043222e75fabf0ec80d2cd7edf6df` and `resync OK`)
- `.\venv\Scripts\python.exe tools\check_plans.py`
- `.\venv\Scripts\python.exe tools\results_sheet.py --check`
- `.\venv\Scripts\python.exe -m unittest tests.test_docs_structure -v`
- `.\venv\Scripts\python.exe tools\gpu_bench.py --encode --out logs\gpu_preview.png`
- Isolated `8010-8012` GPU E2E smoke test via `tools\test_cli.py --y ws://127.0.0.1:8012 --plan tools\plans\ws3_5_smoke_all_cloud.json`
- `git diff --check`

## Risks / rollback

- **GLSL 3.30 compatibility or readback cost**: Keep `moderngl` lazy-imported, use fixed compile-time loop ceilings, and fall back gracefully to CPU Pygame on any GPU initialization/render error.
- **Older NVIDIA drivers on Lab X**: NVENC option profiles fall back automatically to `{}` and then `libx264`.
- **Rollback**: All behavior is gated behind `FYP_RENDERER=gpu` and `FYP_ASYNC_ENCODE=1`; default `cpu` + sync `libx264` path remains unchanged and reverting `feature/gpu-pipeline` leaves `dev` untouched.
