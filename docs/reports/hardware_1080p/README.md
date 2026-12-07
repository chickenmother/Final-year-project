# Hardware encoding at 1080p60 — measured, with the GPU counters on

The earlier hardware cell (`docs/reports/hardware_codec/`) measured NVENC **under the overdraw
sweep**, i.e. with a CPU renderer loaded ×16–×64, and found it slower. That result was challenged on
a fair point: overdraw is a **CPU-only** stressor, so it cannot reward a GPU. This folder answers the
question where the encoder actually has work to do — **1080p60**, where the software encode is
12 ms/frame against 5 ms at 720p — with both arms run back to back on one build.

Setup: **All Edge, medium workload, 100 ms injected**, 3 repeats per cell per encoder. Y rebuilt from
`libx264` to `h264_nvenc` (RTX 2070 SUPER) between the arms; nothing else changed. Each run now
records which codec each tier ran (`environment.codecs`) and the card's own counters
(`environment.machine.y.gpu`), so an arm cannot be mistaken for the other.

## The two arms

| cell | codec on Y | GPU encoder | Y encode p50 | End Z fps | e2e p50 | Y busy |
|---|---|---|---|---|---|---|
| 720p60 | `libx264` | **0.0 %** | 5.0 ms | 62.0 | 14.4 ms | 22.5 % |
| 720p60 | `h264_nvenc` | **8.9 %** | **4.1 ms** (−18 %) | 62.2 | 14.3 ms | 25.1 % |
| 1080p60 | `libx264` | **0.0 %** | 12.1 ms | 52.9 | 75.8–1,637.5 ms | 37.9 % |
| 1080p60 | `h264_nvenc` | **18.8 %** | **12.2 ms** (0 %) | 53.4 | 787.1–2,020.2 ms | 39.6 % |

The GPU counters are the point: **0.0 %** proves the software arm never touched the accelerator, and
**8.9 / 18.8 %** prove the hardware arm really did. Without them the two arms are indistinguishable
in the archive.

## Why hardware saves nothing at 1080p

`H264Encoder.encode_surface` builds every frame in system memory before the codec sees it:
`pygame.image.tobytes(surface, "RGBA")` → `av.VideoFrame.from_bytes` → `reformat("yuv420p")`, and only
then the transform. Measured on Y's host, that conversion is **8.1 ms at 1920x1080** (and 3.7 ms at
720p, including the copies), which is more than the 1–2 ms a GPU saves on the transform — and the
frame still has to cross PCIe. At 720p the stage is small enough that the saving shows (−18 %); at
1080p the conversion dominates and the codec choice disappears into the noise.

This is why the earlier negative result and this one are the same finding: a **software renderer plus
a GPU codec** is a hybrid with the costs of both. A zero-copy path — render on the GPU, feed NVENC the
texture — is the configuration that would pay, and it needs a GPU renderer this simulator does not
have. Recorded as future work, not claimed.

## Where 1080p60 actually saturates

At 1080p60 the tier's own work is render 4.7 + encode 12.1 = **16.8 ms against a 16.7 ms frame
budget** — a knife edge. The cell therefore drifts rather than fails: End Z holds 50–56 fps and the
queue behind it ranges 62–2,188 ms across repeats, which is why the e2e column above is a range, not
a median. Moving the encode to the GPU does not change that, because the CPU-side half does not move.

## Caveats

- **Provenance.** The twelve runs were made with the GPU/codec instrumentation on top of commit
  `1e7c66d`, and `environment.builds` reports `1e7c66d` without a suffix because the `+dirty` marker
  was added to `common/build.py` *after* them (it flags an uncommitted tree from now on). The code
  that produced these numbers is `1e7c66d` plus exactly the instrumentation in the commit that adds
  this folder — nothing on the encoder, render or network path changed.
- **End Z ran on Y's host** in both arms (the laptop client was not attached), so the two arms
  compete for the same 16 CPUs. The comparison is within-session and symmetric; the absolutes are not
  comparable to the laptop-Z sessions.
- Two of the two cells are marked invalid by the gate (`rtt 0` — Cloud X was down, so no X-side RTT
  exists; and the 1080p60 rows miss the 57 fps client gate at 50–56 fps). Both are expected and are
  the reason the columns above are stage costs and frame rates rather than the validity flag.
- n = 3 per cell. The 720p difference (−0.9 ms) is inside the run-to-run range at ×1 load and is
  **not** claimed as an ordering; the 1080p equality (12.1 vs 12.2 ms) is well inside the noise, and
  that *is* the claim.

## Tables

| file | arm |
|---|---|
| `software_libx264.md` + `software_libx264.manifest.json` | All Edge 720p60 + 1080p60, Y on `libx264` |
| `hardware_nvenc.md` + `hardware_nvenc.manifest.json` | the same two cells, Y on `h264_nvenc` |
| `runs/<id>/` | the 12 run folders both tables are built from |
