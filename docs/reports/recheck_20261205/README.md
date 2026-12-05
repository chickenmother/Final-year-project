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
`docs/tests_result.md` §5.9 prints this session beside them, cell by cell, with
the field that explains each difference. Nothing here should be quoted on its own.

**What it showed.** The WAN-side cells reproduced to within a few percent — the
placement result belongs to the pipeline and the injected 100 ms, not to the
evening. The edge-side cells moved with the LAN hop, and they moved *in
proportion to what crosses it*: All Edge, which pushes every video frame over that
hop, tracked it almost one-for-one, while client render, which pushes only state,
moved about a third as much. The `present` question was settled in the same run:
1.4 ms with the window visible, against the 0.1–0.3 ms floor of the hidden-window
sessions.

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
