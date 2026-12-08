# Re-run every in-scope dataset on one build, in one session.
#
#   .\tools\rerun_all.ps1                       # campaign v3 first (the longest)
#   .\tools\rerun_all.ps1 -Skip campaign        # e.g. only the load/stress sets
#
# Each dataset writes its own table/csv/png/manifest into logs\reports\; nothing
# is archived automatically - copy the results into docs\reports\ only after the
# session looks right (see the README of each dataset folder).
#
# Why one script: the archived numbers must all come from one commit. Mixing
# sessions is what produced the "is this stale?" audit in the first place.
param(
    [string[]]$Only = @(),
    [switch]$SkipCampaign,
    # Cloud X's address, used for the outside-view link probe that lands in
    # each session manifest (the field was always empty because the flag was
    # never passed). Empty string disables it.
    [string]$XHost = '100.110.89.20'
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot) | Out-Null
$py = ".\venv\Scripts\python.exe"
$log = "logs\rerun_all.log"
$fail = @()
$expect = @()   # what this script meant to run, for the closing check

# -File passes "-Only a,b" as one string, so split it here rather than silently
# matching nothing.
$Only = @($Only | ForEach-Object { $_ -split "," } | Where-Object { $_ })

function Free-Panels {
    # Panels add machine load on Y's host and inflate its CPU (WS5 audit). They are
    # closed by default; a session that WANTS one to watch (the owner asked to see
    # the panel while it runs) drops logs\keep_panel.flag first, and the cost is then
    # recorded in machine.y like any other process.
    if (Test-Path "logs\keep_panel.flag") {
        "panel kept by request (logs\keep_panel.flag); its cost lands in machine.y" |
            Tee-Object -FilePath $log -Append
        return
    }
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -like "*test_panel*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

function Run-Dataset([string]$name, [string[]]$plans, [int]$repeat, [string[]]$extra = @()) {
    if ($Only.Count -and ($Only -notcontains $name)) { return }
    if ($SkipCampaign -and $name -eq "campaign_v3") { return }
    $script:expect += [pscustomobject]@{ Name = $name; Plans = $plans.Count; Repeat = $repeat }
    $args = @("tools\run_matrix.py")
    foreach ($p in $plans) { $args += @("--plan", "tools\plans\$p.json") }
    $args += @("--repeat", "$repeat", "--aggregate")
    $args += @("--out", "logs\reports\$name.md", "--csv", "logs\reports\$name.csv",
               "--png", "logs\reports\$name.png")
    if ($XHost) { $args += @("--x-host", $XHost) }   # manifest link probe
    $args += $extra
    "=== $name  ($($plans.Count) plans x $repeat)  $(Get-Date -Format HH:mm:ss)" |
        Tee-Object -FilePath $log -Append
    # run_matrix prints its gate warnings (invalid rows) to stderr, and a native
    # stderr line becomes a terminating error while ErrorActionPreference is Stop,
    # which killed this script once. Relax it for the call and judge the result by
    # the exit code instead.
    $was = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $py @args 2>&1 | Tee-Object -FilePath $log -Append
    $code = $LASTEXITCODE
    $ErrorActionPreference = $was
    if ($code -ne 0) { $script:fail += "$name (exit $code)" }
}

Free-Panels

Run-Dataset "campaign_v3" @(
    "ws4_2_wan_100ms_all_cloud", "ws4_2_wan_100ms_offload_ab",
    "ws4_2_wan_100ms_all_edge", "ws4_2_wan_100ms_client_render",
    "ws5_client_render_1080p", "ws5_heavy_client_render") 5 @("--require-valid")

# The rest of the test grid, in priority order (tools/plans/grid_order.txt, written
# by tools/make_grid_plans.py). Tier 1 fills the 720p60 gaps and the comparable
# Offload-C row; the tail is every cell under a spike while the renderer is loaded.
$tiersPath = "tools\plans\tiers.json"
if (Test-Path $tiersPath) {
    $tiers = (Get-Content $tiersPath -Raw | ConvertFrom-Json).tiers
    foreach ($tier in $tiers.PSObject.Properties) {
        Run-Dataset $tier.Name @($tier.Value) 3
    }
} else {
    # The tiers used to be an index slice here ($gridOrder[0..10]) and it silently
    # stranded the twelfth plan in a step that never ran. They are data now, and
    # tools/make_tiers.py proves the split covers every plan exactly once.
    "no tools\plans\tiers.json: run tools/make_tiers.py first" |
        Tee-Object -FilePath $log -Append
}

# 1080p30 declares 30 fps, so the 57 fps client gate does not apply to it.
Run-Dataset "campaign_v3_b_spikes" @(
    "ws5_spike_all_cloud", "ws5_spike_all_edge",
    "ws5_spike_client_render", "ws5_spike_legacy") 3
Run-Dataset "campaign_v3_b_offload_c" @("ws5_offload_c") 3
Run-Dataset "campaign_v3_b_1080p30" @("ws5_1080p30_all_edge") 3 @("--min-z-fps", "29")

# The real-link condition, so every placement has a matched {none, 100 ms, spike}
# triple at the 720p60 medium base cell. Without these four plans the "no injection"
# block was only where a plan happened to omit the delay event.
Run-Dataset "condition_cross" @(
    "ws4_2_none_all_cloud", "ws4_2_none_offload_ab",
    "ws4_2_none_all_edge", "ws4_2_none_client_render") 5

Run-Dataset "render_load" @(
    "ws5_ovd2_client_render", "ws5_ovd2_all_edge",
    "ws5_ovd4_client_render", "ws5_ovd4_all_edge",
    "ws5_ovd8_client_render", "ws5_ovd8_all_edge",
    "ws5_ovd16_client_render", "ws5_ovd16_all_edge",
    "ws5_ovd32_client_render", "ws5_ovd32_all_edge",
    "ws5_ovd64_client_render", "ws5_ovd64_all_edge") 2

Run-Dataset "client_load" @(
    "ws5_cliovd4_client_render", "ws5_cliovd8_client_render",
    "ws5_cliovd12_client_render", "ws5_cliovd16_client_render",
    "ws5_cliovd32_client_render", "ws5_cliovd48_client_render",
    "ws5_cliovd64_client_render", "ws4_2_wan_100ms_all_edge") 2

Run-Dataset "stress_matrix" @(
    "ws5_ovd32_all_cloud", "ws5_ovd32_offload_ab", "ws5_ovd32_offload_c",
    "ws5_ovd32_all_edge", "ws5_ovd32_client_render") 2

# WS6: every dataset this script intended to run must have produced a manifest, and
# every cell must have run `repeat` times. A step that never fires, or runs refused
# because a dashboard paused the session, was otherwise invisible - it happened on
# 2026-12-06 (grid_rest never ran) and again on 2026-12-07 (7 of 20 refused).
foreach ($e in $expect) {
    $man = "logs\reports\$($e.Name).manifest.json"
    if (-not (Test-Path $man)) {
        $script:fail += "$($e.Name): no manifest (the dataset never ran)"
        continue
    }
    $m = Get-Content $man -Raw | ConvertFrom-Json
    $got = @($m.cells | Where-Object { $_.report }).Count
    $want = $e.Plans * $e.Repeat
    if ($got -lt $want) {
        $script:fail += "$($e.Name): $got of $want reports"
    }
}

# WS6: a session is not finished until the design is covered (or the gaps are
# waived with a reason). This is the check that would have caught a table that looked
# complete while 1080p60 heavy and stress had never run.
$was = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $py tools\coverage.py --quiet 2>&1 | Tee-Object -FilePath $log -Append
$cov = $LASTEXITCODE
$ErrorActionPreference = $was
if ($cov -ne 0) { $script:fail += "coverage (exit $cov)" }

if ($fail.Count) {
    "FAILED: $($fail -join ', ')" | Tee-Object -FilePath $log -Append
    exit 1
}
"all datasets done $(Get-Date -Format HH:mm:ss)" | Tee-Object -FilePath $log -Append
