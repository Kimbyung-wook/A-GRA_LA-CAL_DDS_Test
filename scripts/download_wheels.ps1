<#
.SYNOPSIS
  Download every package in requirements.txt as wheels, for installing on a machine without internet.

.DESCRIPTION
  Run on a machine with internet, copy the repository together with the wheel folder and third_party\
  (the exip source, not in git), then on the target run: scripts\setup.ps1 -Pip -Wheelhouse wheels
  The Python 3.12.10 installer itself is not included; bring it separately.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\download_wheels.ps1
  powershell -ExecutionPolicy Bypass -File scripts\download_wheels.ps1 -Platform manylinux2014_x86_64
#>
param(
    [string]$Dest = "wheels",
    [string]$Platform = "win_amd64"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$vpy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $vpy)) { throw ".venv not found. Run scripts\setup.ps1 first." }

# A venv made by uv has no pip; add it (pip stays out of requirements.txt).
& $vpy -m pip --version *> $null
if ($LASTEXITCODE -ne 0) { & $vpy -m ensurepip --upgrade | Out-Null }

# pip download evaluates environment markers for the target, so colorama is fetched only for Windows.
& $vpy -m pip download -r requirements.txt -d $Dest --only-binary=:all: `
    --platform $Platform --python-version 3.12 --implementation cp --abi cp312
if ($LASTEXITCODE -ne 0) { throw "pip download failed" }
Write-Host "Wheels for $Platform / CPython 3.12 are in $Dest\"

if (-not (Test-Path "third_party\exip-0.5.4")) {
    & $vpy tools/build_exi.py --fetch
    if ($LASTEXITCODE -ne 0) { throw "exip download or build failed" }
}
Write-Host "Copy $Dest\ and third_party\ together with the repository."
