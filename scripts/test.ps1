<#
.SYNOPSIS
  Verify the environment built by scripts/setup.ps1: unit/E2E tests, then the demos.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\test.ps1
  powershell -ExecutionPolicy Bypass -File scripts\test.ps1 -SkipDemo
#>
param([switch]$SkipDemo)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$vpy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { throw ".venv not found. Run scripts\setup.ps1 first." }

$steps = @(, @("pytest (includes the 2-server DDS, EXI and DMS gateway tests)", @("-m", "pytest", "-q")))
if (-not $SkipDemo) {
    $steps += , @("demo: 1 server, local routing", @("tools/run_demo.py", "--no-browser"))
    $steps += , @("demo: 2 servers bridged by Cyclone DDS", @("tools/run_demo.py", "--dds", "--no-browser"))
}
foreach ($s in $steps) {
    Write-Host "== $($s[0])"
    & $vpy @($s[1])
    if ($LASTEXITCODE -ne 0) { throw "FAILED: $($s[0])" }
}
Write-Host "All checks passed (Python $(& $vpy -c 'import platform; print(platform.python_version())'))."
