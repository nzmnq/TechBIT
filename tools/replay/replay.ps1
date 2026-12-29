# TechBIT replay wrapper for Windows PowerShell
# Usage: .\tools\replay\replay.ps1 <recording dir or SD csv> [--truck] [--sweep-truck] [--cfg '{...}']
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Py = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $Py) { $Py = (Get-Command python3 -ErrorAction SilentlyContinue) }
if (-not $Py) {
    Write-Error "Python 3 not found in PATH."
    exit 1
}
& $Py.Source (Join-Path $ScriptDir "replay.py") @args
exit $LASTEXITCODE
