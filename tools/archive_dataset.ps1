# Archive a re-measured dataset: runs, aggregate table, session manifest.
#
#   .\tools\archive_dataset.ps1 -Dataset campaign_v3 -Copy "campaign_v3=comparison_campaign_v3"
#   .\tools\archive_dataset.ps1 -Dataset campaign_v3_b `
#       -Copy "campaign_v3_b_spikes=comparison_spikes_offload_c",`
#             "campaign_v3_b_1080p30=comparison_1080p30"
#
# A -Copy entry is <stem of logs\reports\<stem>.md> = <target name inside the
# dataset folder>. The script copies that table (.md/.csv/.png) and its manifest,
# then copies every report id listed in the tables into runs\<id>\ and removes
# runs that are no longer quoted. -WhatIf prints the plan without touching disk.
param(
    [Parameter(Mandatory = $true)][string]$Dataset,
    [Parameter(Mandatory = $true)][string[]]$Copy,
    [switch]$WhatIf
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot) | Out-Null

# "-File script.ps1 -Copy a=b,c=d" arrives as ONE string, so split it here rather
# than failing on a 200-character "file name".
$Copy = @($Copy | ForEach-Object { $_ -split "," } | Where-Object { $_ })

$dest = "docs\reports\$Dataset"
if (-not (Test-Path $dest)) { throw "$dest does not exist (create it with its README first)" }

$ids = New-Object System.Collections.Generic.List[string]
foreach ($entry in $Copy) {
    $src, $target = $entry.Split("=")
    $md = "logs\reports\$src.md"
    if (-not (Test-Path $md)) { throw "$md not found - did the matrix finish?" }
    foreach ($ext in ".md", ".csv", ".png") {
        $from = "logs\reports\$src$ext"
        if (Test-Path $from) {
            $to = Join-Path $dest "$target$ext"
            Write-Host "  $from -> $to"
            if (-not $WhatIf) { Copy-Item $from $to -Force }
        }
    }
    # report ids appear in the tables as 20261205-172233, quoted or bare
    foreach ($m in Select-String -Path $md -Pattern '\b(\d{8}-\d{6})\b' -AllMatches) {
        foreach ($hit in $m.Matches) {
            if (-not $ids.Contains($hit.Groups[1].Value)) { $ids.Add($hit.Groups[1].Value) }
        }
    }
}

# manifest(s): one session keeps the plain name, several keep theirs
$manifests = @()
foreach ($entry in $Copy) {
    $src = $entry.Split("=")[0]
    $m = "logs\reports\$src.manifest.json"
    if (Test-Path $m) { $manifests += , @($src, $m) }
}
if ($manifests.Count -eq 0) { throw "no manifest found for $Dataset - refusing to archive without provenance" }
foreach ($pair in $manifests) {
    $name = if ($manifests.Count -eq 1) { "manifest.json" } else { "manifest_$($pair[0]).json" }
    $to = Join-Path $dest $name
    $commit = (Get-Content $pair[1] -Raw | ConvertFrom-Json).commit
    Write-Host "  $($pair[1]) -> $to (commit $commit)"
    if (-not $WhatIf) { Copy-Item $pair[1] $to -Force }
}

$runs = Join-Path $dest "runs"
if (-not $WhatIf) { New-Item -ItemType Directory -Force -Path $runs | Out-Null }
$old = @()
if (Test-Path $runs) { $old = Get-ChildItem $runs -Directory | Select-Object -ExpandProperty Name }

$missing = @()
foreach ($id in $ids) {
    $from = "logs\reports\$id"
    if (-not (Test-Path $from)) { $missing += $id; continue }
    if (-not $WhatIf) { Copy-Item $from (Join-Path $runs $id) -Recurse -Force }
}
$stale = $old | Where-Object { $ids -notcontains $_ }
Write-Host "  ${Dataset}: $($ids.Count) run(s) quoted, $($missing.Count) missing from logs, $($stale.Count) previous run(s) to drop"
if ($missing.Count) { Write-Warning "not in logs\reports (already archived elsewhere?): $($missing -join ', ')" }
if (-not $WhatIf) {
    foreach ($name in $stale) { Remove-Item -LiteralPath (Join-Path $runs $name) -Recurse -Force }
}
if (-not $WhatIf) {
    .\venv\Scripts\python.exe tools\results_sheet.py --write
}
