<#
.SYNOPSIS
  Start the Local Web Studio (http://127.0.0.1:8600) and open it in the default browser.

.DESCRIPTION
  Checks the Python environment, the built interface and the port, then starts one studio server on the
  loopback interface (not reachable from other computers). If a studio already answers on the port, it only
  opens the browser. The legacy Streamlit fallback is isolated in scripts/legacy/run-legacy.ps1. Closing or refreshing the browser does not stop a running
  simulation; Ctrl+C stops the server, whose persisted jobs support recovery.
.EXAMPLE
  .\scripts\legacy\run.ps1
  .\scripts\legacy\run.ps1 -Port 8610 -NoBrowser
#>
param([int]$Port = 8600, [switch]$NoBrowser)
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location -Path $repoRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "The Python environment is missing. Run setup.ps1 (or '1 - Install.cmd') first." -ForegroundColor Red
    exit 1
}
if ($Port -eq 8501) { Write-Host "Port 8501 is reserved for the Streamlit application; choose another." -ForegroundColor Red; exit 1 }
if (-not (Test-Path (Join-Path $repoRoot "frontend\dist\index.html"))) {
    Write-Host "The studio interface is not built yet. Run '1 - Install.cmd' or the root BAT --build first." -ForegroundColor Red
    exit 1
}
& $python -c "import fastapi, sqlalchemy, bns_studio" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "The studio backend is not installed in .venv. Run '1 - Install.cmd' (setup.ps1) first." -ForegroundColor Red
    exit 1
}

$studioArgs = @("-m", "bns_studio", "--port", "$Port")
if ($NoBrowser) { $studioArgs += "--no-browser" }
# bns_studio checks for a running studio (opens it instead) and for another program on the port itself
& $python @studioArgs
exit $LASTEXITCODE
