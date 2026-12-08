# Rendering at the delivery size — the 1080p60 boundary was the upscale

The results document says the 1080p60 streaming cell saturates because the tier's per-frame chain
exceeds the 16.7 ms budget, and that one of the three terms — the resize — is removable. This folder
measures it: the same cell, the same scene, the same entity counts, drawn straight into a 1920×1080
frame with every coordinate scaled instead of rendered at 1280×720 and upscaled.

Flag: **`FYP_RENDER_NATIVE=1`** on the rendering tier (off by default — the shipped path is
unchanged, which is pinned by a test). This arm: Y restarted with the flag, **All Edge, 1080×1920 @
60 Hz, medium, 100 ms injected**, 3 runs, against the 3-run baseline measured earlier the same
afternoon (`docs/reports/hardware_1080p/`, software arm).

## The two arms

| arm | Y render | Y encode | per-frame work | implied capacity | Z fps | e2e |
|---|---|---|---|---|---|---|
| upscaled 1280×720 → 1920×1080 (baseline) | 4.67 ms | 12.09 ms | **16.76 ms** | 59.7 fps | **52.9** (49.8–56.0) | 75.8 → **1,637.5** ms |
| **drawn at 1920×1080** | **1.22 ms** | **10.12 ms** | **11.35 ms** | **88.1 fps** | **60.1** (59.9–60.3) | 89.5–93.0 ms |

Two things change at once and only one of them was predicted:

1. **The resize was worth 3.45 ms**, close to the 2.27 ms the renderer costs in isolation offline
   (3.29 → 1.02 ms) — the rig pays a little more because it is doing it under a live encode.
2. **The encode also fell 12.09 → 10.12 ms.** That was not predicted. A frame drawn at the delivery
   size is sharper than one that has been upscaled, so the codec has different work to do; the
   saving should be treated as an observation of this renderer, not as a law.

The consequence is the one that matters: **the cell stops being bimodal.** Upscaled, it ranged from a
clean 75.8 ms to a 1,637.5 ms queue across three repeats — the knife edge in the data. Drawn natively,
it holds **60.1 fps at 89.5–93.0 ms in all three runs**. The median latency is a little higher than
the baseline's *best* run and far below its worst; what is bought is that the outcome no longer
depends on where the queue happens to settle.

## How to read it against §4.9

This is the first of §4.9's "two cheaper levers" and the only one measured end to end. It does **not**
say GPU acceleration was unnecessary — it says the boundary that hardware encoding failed to move was
never the codec's to begin with: 16.76 ms of work, of which the transform was ~4 ms, the conversion
~8 ms and the resize ~3.5 ms. Remove the resize and the same software encoder reaches 88 fps of
capacity.

## The second lever does not work, and that is worth recording

The same table made an RGB-native codec look like the next thing to try: `libx264rgb` is in this
wheel and accepts `rgb24`, so the `RGBA → yuv420p` reformat could be skipped entirely. Measured at
1920×1080 on a representative frame (40 sprites, 40 circles), convert + encode:

| path | time | frame |
|---|---|---|
| current: `RGBA` → `reformat(yuv420p)` → `libx264` | **10.21 ms** | 0.4 KB |
| skip the reformat: `RGB` rows straight into `rgb24` → `libx264rgb` | **9.85 ms** | 0.4 KB |
| reformat to `bgr24` and keep `libx264rgb` | 5.83 vs 5.03 ms (flat frame, still reformats) | — |

**0.36 ms — 3 %, in the right direction and not enough to matter.** The reason is simple once seen:
somebody has to turn RGB into YUV, and if the pipeline does not do it, `libx264rgb` does it inside the
encoder. The conversion is **intrinsic to rendering in RGB and encoding in YUV**; it is not waste that
a pixel format can remove. Only two things can: a renderer that produces YUV directly (not practical
with pygame surfaces), or zero-copy on a GPU, where the conversion happens in the encoder's own
colour-space hardware and never touches system memory.

That closes the cheaper levers honestly: **one worked** — 5.4 ms of work removed by rendering at the
delivery size — **and one did not**: 0.36 ms from the pixel format. Zero-copy remains the only route
to the conversion, and it is a renderer project.

## Caveats

- **3 runs per arm**, and the baseline was measured earlier the same session with X on `libx264`
  while this arm ran with X on `h264_nvenc` — irrelevant here, because in All Edge X runs only `L`,
  and the folder records `environment.codecs` either way.
- **The scene is the same, the coordinates are not identical.** Native mode scales the drawing
  geometry, so the picture matches the *layout* of the upscaled frame rather than being a
  pixel-for-pixel superset of it. That is what a native-resolution renderer does; it is not a
  like-for-like image comparison.
- Native mode builds scaled sprite surfaces on the first frame and caches them, so the first frame is
  more expensive than the rest (a test pins that the steady state does no resize at all).
