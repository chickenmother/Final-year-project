# Commands

Windows/PowerShell, Python 3.13.9.

```powershell
py -3.13 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\run_local.cmd
.\venv\Scripts\python.exe selftest.py
.\venv\Scripts\python.exe -m unittest discover -s tests -v
.\venv\Scripts\python.exe tools\test_cli.py --y ws://127.0.0.1:8002 --plan tools\plans\ws2_1_smoke.json
.\venv\Scripts\python.exe tools\test_cli.py --y ws://127.0.0.1:8002 --plan tools\plans\ws1_3_a1.json
.\venv\Scripts\python.exe tools\test_panel.py --y ws://127.0.0.1:8002 --plan tools\plans\ws2_1_smoke.json
.\run_panel.cmd
.\run_panel.cmd 192.168.0.182 tools\plans\ws3_1_all_cloud.json
.\compare.cmd --workload medium
```

- **Tools are run from the project root with the venv interpreter**
  (`.\venv\Scripts\python.exe tools\<tool>.py`). A bare `compare_reports.py`/`test_cli.py` is not on
  `PATH`, `python` on `PATH` is the Store stub, and `venv\` lives inside `Final-year-project\` — so
  `cd C:\Users\as041\Work\FYP; .\venv\Scripts\python.exe …` fails.
  `compare.cmd` is the exception that proves it: it `cd`s to the project root itself, so it works
  from any directory and its `--out`/`--csv` are repo-relative.

- Ports: X 8001, Y 8000, Y dashboard/test 8002.
- Dashboard: `web/dashboard.html?ip=<Y_ADDRESS>`.
- Unattended Z: `$env:FYP_TEST = "1"` before `run_z.cmd`, `.\run_z_test.cmd [Y_IP] [gpu|cpu] [quality]`, or the panel's **Launch Z (test)**.
- Panel logic tests: `tests/test_panel_model.py`; Tk build/close: `tests/test_panel_smoke.py`.
- Runtime X preset (WS2.3): panel **Apply video to X**, or the Y dashboard message
  `{"cmd":"x_video","preset":"A1"}` (`A0`/`A1`/`A2`/`intra`).
- Client window policy on Z (WS5): `FYP_WIN_SIZE` takes a **policy**, not only a size —
  `auto` (default) makes Z's window follow the stream so the client never scales a frame,
  `fit` clamps it to Z's desktop (a small real client), and `1280x720` (or any `WxH`) keeps one
  fixed window and scales every frame (the old behaviour, useful to measure a limited client).
  Change it at runtime from the panel (**Z** row + **Apply Z**) or with
  `{"cmd":"display","mode":"auto|fit|fixed","size":[1920,1080]}` on Y's dashboard socket; Z reports
  the applied window in every input message and it is recorded as `environment.z_display`.
- Task placement (WS3.1–WS3.3): panel **Apply placement**, or `{"cmd":"placement","pattern":"all_cloud"}`
  (`legacy`/`all_cloud`/`offload_ab`/`all_edge`). Bundled plans: `ws3_1_all_cloud.json`,
  `ws3_2_offload_ab.json`, `ws3_3_all_edge.json` in `tools/plans/`
  (`.\venv\Scripts\python.exe tools\test_cli.py --plan tools\plans\ws3_3_all_edge.json`).
- Client render (WS5): the pattern `client_render` puts **D and E on End Z**, so nothing is encoded at
  all — Y ships the game state over a state channel (~7-8 KB/tick) and Z draws it. Bundled plan:
  `.\\venv\\Scripts\\python.exe tools\\test_cli.py --plan tools\\plans\\ws5_client_render.json`
  (`{"cmd":"placement","pattern":"client_render"}` switches it live). The plan's `y_video.size` is the
  size Z renders at; Z must run the current build (its `state` handler is new) and X needs no update —
  Y tells X that A-E are not its own.

- Comparison (WS4.2): `.\compare.cmd --workload medium` (or
  `.\venv\Scripts\python.exe tools\compare_reports.py --workload medium` from the project root).
  Add `--out logs\reports\comparison.md --csv logs\reports\comparison.csv`; `--ids` for explicit
  reports. `compare.cmd` works from any directory and keeps those paths repo-relative.
- Campaign (WS4.3): `.\venv\Scripts\python.exe tools\run_matrix.py --repeat 3 --x-host <X_ADDRESS>`
  `--plan tools\plans\ws4_2_wan_100ms_all_cloud.json --plan … --require-valid`
  `--out logs\reports\comparison_campaign.md`. Start X/Y/Z first; run the capacity plan
  (`ws4_3_z_capacity.json`) once before the matrix. Freeze the video setting on **Y's** environment
  (`FYP_VIDEO_SIZE`, `FYP_VIDEO_FPS`). Writes the table, a CSV and `<out>.manifest.json`.
- Matched WAN runs (same workload, ~60 s each): `ws3_1_all_cloud_medium.json`,
  `ws3_2_offload_ab.json`, `ws3_3_all_edge.json`, then the comparison above.
  All Edge cannot use the A1 X preset (Y encodes), so it runs `current` by design.
- Free placement (WS3.5): set `"placement": "custom"` plus a `placement_tasks` table, or edit the
  panel's *Task placement* rows. Bundled chains:
  `.\venv\Scripts\python.exe tools\test_cli.py --plan tools\plans\ws3_5_pipeline_on_y.json`
  (`pipeline_on_y`, `split_ab`, `pixels`, `pixels_30s`, `pixels_raw`, `all_on_y`).
  Raw pixels instead of JPEG over a D→E split: `$env:FYP_PIXELS_RAW = "1"` on the rendering tier
  (2.8 MB per 1280x720 frame; expect a frame-rate drop on a real link).
  Inspect one report's chain fields (a folder, the file, or a bare id all work):
  `.\venv\Scripts\python.exe tools\report_peek.py logs\reports\20261126-154658`.
- Regression smoke for the three presets (10 s each): `ws3_5_smoke_all_cloud.json`,
  `ws3_5_smoke_offload_ab.json`, `ws3_5_smoke_all_edge.json`.
- Plan-schema gate (loads and validates every bundled plan):
  `.\venv\Scripts\python.exe tools\check_plans.py`.
- Isolated-port stack for a second session (does not touch 8000/8002):
  `$env:FYP_X_PORT="8011"` for X; `$env:FYP_X_PORT="8011"; $env:FYP_Y_PORT_Z="8010";
  $env:FYP_Y_PORT_DASH="8012"` for Y; `$env:FYP_Y_URI="ws://127.0.0.1:8010"; $env:FYP_TEST="1"`
  for Z; then point the CLI at `--y ws://127.0.0.1:8012`.
- Opt-in Hybrid GPU renderer & async tuned NVENC (Path A, leaves CPU baseline unchanged):
  `$env:FYP_RENDERER="gpu"` (`cpu` default), `$env:FYP_GPU_QUALITY="low|medium|high|ultra|stress"`
  (`render_overdraw` 2/8/32/64 escalates automatically), `$env:FYP_ASYNC_ENCODE="1"` (offloads Cloud X
  H.264 encoding onto a single worker thread), `$env:FYP_X_ENCODER="h264_nvenc"`.
  Benchmark + save preview PNG: `.\venv\Scripts\python.exe tools\gpu_bench.py --encode --out logs\gpu_preview.png`.
  Live windowed local GPU floor on Z or X (auto-archives & pushes with `--push`):
  `.\run_local_gpu.cmd --push` (or single run:
  `.\venv\Scripts\python.exe tools\local_bench.py --renderer gpu --quality high --size 1920x1080`).
