<#
.SYNOPSIS
  Build the project environment (.venv, Python 3.12.10) on a new machine.

.DESCRIPTION
  With uv installed, the environment is built from uv.lock (uv sync --frozen).
  Without uv, or with -Pip, a venv is created from a local Python 3.12.10 and
  requirements.txt is installed with pip. -Wheelhouse installs offline from a
  folder made by scripts/download_wheels.ps1.
  The EXI codec for the DMS gateway is then built with zig cc. exip is taken from third_party/ and
  downloaded only if it is missing and -Wheelhouse is not set. -SkipExi leaves the codec unbuilt.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Pip
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Pip -Wheelhouse wheels
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -SkipExi
#>
param(
    [switch]$Pip,
    [string]$Wheelhouse = "",
    [string]$Python = "",
    [switch]$SkipExi
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Required = "3.12.10"
Set-Location $Root

function Invoke-Checked([string]$Exe, [string[]]$Arguments) {
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "failed ($LASTEXITCODE): $Exe $($Arguments -join ' ')" }
}

$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv -and -not $Pip -and -not $Wheelhouse) {
    Write-Host "== uv sync (Python $Required, versions from uv.lock)"
    Invoke-Checked "uv" @("sync", "--frozen")
} else {
    # Find a Python 3.12.10: -Python, then the py launcher, then python on PATH.
    $candidates = @()
    if ($Python) { $candidates += , @($Python) }
    if (Get-Command py -ErrorAction SilentlyContinue) { $candidates += , @("py", "-3.12") }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += , @("python") }
    $py = $null
    foreach ($c in $candidates) {
        $exe = $c[0]; $pre = @($c | Select-Object -Skip 1)
        $ver = (& $exe @pre -c "import platform; print(platform.python_version())" 2>$null)
        if ($ver -eq $Required) { $py = $c; break }
        if ($ver) { Write-Host "   skip $($c -join ' '): Python $ver" }
    }
    if (-not $py) {
        throw "Python $Required not found. Install it from https://www.python.org/downloads/release/python-31210/ or pass -Python <path to python.exe>."
    }
    $exe = $py[0]; $pre = @($py | Select-Object -Skip 1)
    Write-Host "== venv with $($py -join ' ') (Python $Required)"
    if (Test-Path .venv) { Remove-Item -Recurse -Force .venv }
    Invoke-Checked $exe ($pre + @("-m", "venv", ".venv"))
    $vpy = Join-Path $Root ".venv\Scripts\python.exe"
    if ($Wheelhouse) {
        Write-Host "== pip install (offline, $Wheelhouse)"
        Invoke-Checked $vpy @("-m", "pip", "install", "--no-index", "--find-links", $Wheelhouse, "-r", "requirements.txt")
    } else {
        Write-Host "== pip install -r requirements.txt"
        Invoke-Checked $vpy @("-m", "pip", "install", "--upgrade", "pip")
        Invoke-Checked $vpy @("-m", "pip", "install", "-r", "requirements.txt")
    }
}

$vpy = Join-Path $Root ".venv\Scripts\python.exe"
Invoke-Checked $vpy @("-c", "import platform, cyclonedds, lxml, websockets, xmlschema, yaml; print('ok: Python', platform.python_version())")

if ($SkipExi) {
    Write-Host "== EXI codec skipped: the DMS gateway and its tests need tools/build_exi.py"
} else {
    $exiArgs = @("tools/build_exi.py")
    if (-not (Test-Path "third_party\exip-0.5.4")) {
        if ($Wheelhouse) {
            throw "third_party\exip-0.5.4 not found. Copy third_party\ from the machine that ran download_wheels.ps1, or pass -SkipExi."
        }
        $exiArgs += "--fetch"
    }
    Write-Host "== EXI codec (exip + zig cc)"
    Invoke-Checked $vpy $exiArgs
    Invoke-Checked $vpy @("-c", "from dms.exi import ExiCodec; ExiCodec().close(); print('ok: EXI codec')")
}
Write-Host "Done. Next: powershell -ExecutionPolicy Bypass -File scripts\test.ps1"
