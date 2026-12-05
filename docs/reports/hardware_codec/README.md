# Hardware codecs — measured, and they did not help in this implementation

The render-load sweep (`docs/reports/render_load/`) located a boundary: with a **software** codec the server
saturates first, at about half the load, because it renders the scene *and* encodes it while the client only
decodes. The obvious next question was whether a hardware codec moves that boundary, since NVENC/NVDEC are
what make commercial cloud gaming viable. This folder answers it with a negative — and a specific reason.

Setup: same three machines and cells as the sweep (`ws5_ovd{16,32,64}` × {client_render, all_edge}, 2
repeats, **12/12 valid**), with Y rebuilt on **`h264_nvenc`** (RTX 2070 SUPER, confirmed in Y's banner:
`Y fallback encoder: H.264 via h264_nvenc`). A separate probe put Z on **`h264_qsv`** (Intel Quick Sync,
confirmed by Z: `H.264 decoder: h264_qsv (hardware)`).

## Server side: NVENC made the server *slower*

| overdraw | libx264 (software) | **NVENC** | change |
|---|---|---|---|
| ×16 | 10.91 ms/frame → 60.0 fps | **14.77 ms/frame → 60.0 fps** | **+3.9 ms** |
| **×32** | 18.61 ms/frame → **56.2 fps** | **19.79 ms/frame → 46.8 fps** | **+1.2 ms, −9.4 fps** |
| ×64 | 27.37 ms/frame → 34.7 fps | **29.52 ms/frame → 30.3 fps** | +2.2 ms |

The boundary did not move outward; it moved **inward**. The encode stage itself barely changed (4.5–5.6 ms
with NVENC against 4.8–6.4 ms with libx264) — what grew is Y's **render** stage (5.8 → 8.9 ms at ×16), i.e.
the CPU-side work around the encoder: converting the pygame surface to yuv420p and uploading it every frame,
plus the NVENC session's own bookkeeping, both competing with the renderer for the same core.

## Client side: QSV decode was ~3× slower than software

One 20 s All Edge run at 720p60 with `FYP_Z_DECODER=h264_qsv`:

| Z decoder | Z fps | Z CPU | e2e |
|---|---|---|---|
| software `h264` | **60.0** | 0.68 cores | 21 ms |
| **`h264_qsv`** (hardware) | **18.6 → 13.7** | **1.07 cores** | 2.8–3.5 s |

PyAV's hardware path downloads every decoded frame back to system memory, and that copy costs far more than
the transform it saves. (Caveat on the instrumentation: `z_decode` times only `decoder.decode()` and reads
5.4 ms, so the cost lands outside the stage it is attributed to — the *effect* is what is measured here.)

## What this means — and what it does not mean

**Both hardware paths are dominated by host↔device copies, not by the codec transform.** In this pipeline the
CPU saved by moving H.264 onto a dedicated engine is smaller than the CPU spent feeding it. So:

1. The software-codec campaigns (`campaign_v2`/`v3`) are the honest baseline **for this implementation**, and
   the "server saturates first" boundary is a property of *this* pipeline rather than of cloud gaming.
2. The reversal predicted in the report draft (NVENC/QSV moving the boundary) **did not happen**, and the
   prediction is recorded here as falsified rather than quietly dropped.
3. What *would* test the hardware argument properly is a **zero-copy** pipeline — surfaces that never leave
   the GPU (D3D11 texture → NV12 → NVENC; NVDEC → D3D11 texture → present). That is a different client and
   encoder architecture, not a flag on this one, and it is out of scope for this submission. It is the honest
   "future work" line: *our numbers bound CPU-side codecs on a CPU renderer; they do not bound hardware
   pipelines.*

## Files

- `comparison_nvenc.md` — the NVENC sweep (e2e, Z fps, per-tier stage costs, limiting tier's ms/frame,
  implied capacity, CPU).
- `comparison_nvenc_latency.md` — the same session's aggregated latency table.
- `manifest_nvenc.json` — session manifest (commit, hosts, report ids).
- `runs/<id>/` — 12 NVENC reports + the single `h264_qsv` probe (`20261205-125105`).
- Software baseline to compare against: `docs/reports/render_load/comparison_render_load.md`.
- Reproduce: `set FYP_Y_ENCODER=h264_nvenc` before starting Y, then
  `tools/run_matrix.py --plan tools\plans\ws5_ovd16_client_render.json … --repeat 2`.
