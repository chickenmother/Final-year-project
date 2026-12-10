# Test notifications (Discord webhook)

Send progress messages to the Discord channel while running long test batches.

## Configuration

- Store the webhook URL in `.env` at the repository root as `FYP_DISCORD_WEBHOOK=...` (see `.env.example`).
- `.env` is git-ignored via `.gitignore`. **Never** commit or paste the webhook URL into tracked files (`AGENTS.md`, `docs/`, code, or `sync.txt`).

## Cadence and timing

- **When to send**:
  - At **start** of a test run / matrix tier.
  - Every **~5 minutes** as a progress check (adjusted to the total test length; `--notify-interval 300` by default in `tools/run_matrix.py`, `0` disables periodic updates).
  - At **end** or on failure/issue.
- **Timing rule (minimize measurement impact)**:
  - Periodic progress notifications are fired **between cells / during the inter-cell gap and 5 s warm-up** — never mid-measurement window — so the 60 s latency/CPU samples remain unaffected.

## Usage

- **Automatic in matrix batches**: `tools/run_matrix.py` (and `tools/rerun_all.ps1`) uses `common.notify.ProgressNotifier` automatically whenever `FYP_DISCORD_WEBHOOK` is set (`--no-notify` disables it).
- **Manual ping**:
  ```powershell
  .\venv\Scripts\python.exe -m common.notify "message text"
  ```
