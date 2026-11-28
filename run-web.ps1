<#
.SYNOPSIS
  Start the Local Web Studio (http://127.0.0.1:8600) and open it in the default browser.

.DESCRIPTION
  Checks the Python environment, the built interface and the port, then starts one studio server on the
  loopback interface (not reachable from other computers). If a studio already answers on the port, it only
  opens the browser. Port 8501 stays reserved for the Streamlit application, which keeps working
  (run.ps1) until the studio reaches parity. Closing or refreshing the browser does not stop a running
  simulation; closing this window stops the server (recovery of interrupted runs: Phase 2).
.EXAMPLE
  .\run-web.ps1
  .\run-web.ps1 -Port 8610 -NoBrowser
#>
param([int]$Port = 8600, [switch]$NoBrowser)
Set-Location -Path $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "The Python environment is missing. Run setup.ps1 (or '1 - Install.cmd') first." -ForegroundColor Red
    exit 1
}
if ($Port -eq 8501) { Write-Host "Port 8501 is reserved for the Streamlit application; choose another." -ForegroundColor Red; exit 1 }
if (-not (Test-Path (Join-Path $PSScriptRoot "frontend\dist\index.html"))) {
    Write-Host "The studio interface is not built yet. Run .\build-web.ps1 first." -ForegroundColor Red
    exit 1
}
& $python -c "import fastapi, sqlalchemy, bns_studio" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "The studio backend is not installed in .venv. Run 'uv sync' (or setup.ps1) first." -ForegroundColor Red
    exit 1
}

$studioArgs = @("-m", "bns_studio", "--port", "$Port")
if ($NoBrowser) { $studioArgs += "--no-browser" }
# bns_studio checks for a running studio (opens it instead) and for another program on the port itself
& $python @studioArgs
exit $LASTEXITCODE
