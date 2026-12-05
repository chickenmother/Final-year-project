# Re-measurement of the whole matrix — the reproducibility check

**Why this folder exists.** The datasets in this directory were measured across
several sessions, and an audit before writing the results document found two
fields that moved between them:

1. **`present`** on the client read 1.4 ms in the campaign and 0.1–0.3 ms in the
   load sweeps, because those sessions ran with the client's window behind the
   console (a hidden window's flip returns immediately);
2. **the Y↔Z LAN hop** (`rtt_zy`) read 5–6 ms in the campaign and 10–14 ms in the
   later sweeps.

Neither is a property of the code, and neither can be fixed by re-reading the
archive. So the entire matrix — campaign, batch B, both load sweeps and the stress
matrix — was measured again in one session on one build, with the dashboard
panels closed and the client window visible.

**What this folder is for.** It is a *cross-check*, not a replacement: the
official numbers stay in their own datasets (`campaign_v3/` and friends), and
`docs/test_history.md` prints this session beside them, cell by cell, with
the field that explains each difference. Nothing here should be quoted on its own.

**What it showed.** The WAN-side cells reproduced (−1.2 % to +3.6 %), so the
placement result belongs to the pipeline and the injected 100 ms rather than to
the evening. The edge-side cells moved with the LAN hop, and they moved in
proportion to how much *waits* for that hop: All Edge, whose viewer waits for each
frame, moved about 2.5× as far as client render, whose late state message is
superseded by the next tick. Two cells did not reproduce — All Cloud at ×32 and
client render at ×48 both sit on their boundary, where a 30 % throughput difference
becomes a 4× latency difference. The full cell-by-cell comparison is in
[`../../test_history.md`](../../test_history.md); the medians this session produces
are the tables of [`../../tests_result.md`](../../tests_result.md). The `present`
question was settled here too: 1.4 ms with the window visible, against the
0.1–0.3 ms floor of the hidden-window sessions.

One caveat this folder records rather than hides: the three tiers were not
restarted for the session, so they ran the build they had been started with, while
the working tree advanced with documentation commits. Each manifest therefore
records a different tree commit (`30f45c7` … `5101ce3`); none of them touches the
pipeline.

**Layout.** One `runs/<id>/` per run (`.json`, `.csv`, `.png`), the aggregate
tables per dataset (`comparison_*.md/.csv/.png`) and one session manifest per
matrix (`manifest_*.json`, with the commit date). Every run id in the tables is
present under `runs/`.

**Regenerate.**

```powershell
powershell -ExecutionPolicy Bypass -File tools\rerun_all.ps1
.\tools\archive_dataset.ps1 -Dataset recheck_20261205 `
    -Copy "campaign_v3=comparison_campaign", "campaign_v3_b_spikes=comparison_spikes", `
          "campaign_v3_b_offload_c=comparison_offload_c", `
          "campaign_v3_b_1080p30=comparison_1080p30", `
          "render_load=comparison_render_load", "client_load=comparison_client_load", `
          "stress_matrix=comparison_stress"
```
