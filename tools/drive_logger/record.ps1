<#
Starts the TechBIT drive logger on Windows with a Python interpreter that has pyserial.
Usage:
  .\tools\drive_logger\record.ps1
  .\tools\drive_logger\record.ps1 --port COM5 --quiet
  .\tools\drive_logger\record.ps1 rebuild "$env:USERPROFILE\TechBIT-drives\2026-12-22_10-00-00_boot0001"
#>
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$LoggerPy  = Join-Path $ScriptDir "drive_logger.py"

$Candidates = @(
    "C:\.platformio\penv\Scripts\python.exe",
    (Join-Path $env:USERPROFILE ".platformio\penv\Scripts\python.exe"),
    "python",
    "python3",
    "py"
)

$Chosen = $null
foreach ($Cand in $Candidates) {
    $Cmd = Get-Command $Cand -ErrorAction SilentlyContinue
    if (-not $Cmd) { continue }
    $Exe = $Cmd.Source
    & $Exe -c "import serial" *> $null
    if ($LASTEXITCODE -eq 0) {
        $Chosen = $Exe
        break
    }
}

if (-not $Chosen) {
    Write-Error "Не знайдено Python з бібліотекою pyserial. Встанови: python -m pip install pyserial"
    exit 1
}

& $Chosen $LoggerPy @args
exit $LASTEXITCODE
