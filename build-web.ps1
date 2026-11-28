<#
.SYNOPSIS
  Build the Local Web Studio interface (frontend/dist), served by the studio backend (run-web.ps1).

.DESCRIPTION
  Needs Node.js 22+ and pnpm 10+ for the build only; the built application runs without Node.
  Installs the locked dependencies (pnpm-lock.yaml), regenerates nothing (the typed API client is
  committed with the OpenAPI document it came from), type-checks and builds. All fonts, icons and map
  assets are bundled locally: the result works offline.
.EXAMPLE
  .\build-web.ps1
  .\build-web.ps1 -SkipChecks     # build only (no type check)
#>
param([switch]$SkipChecks)
$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "frontend")

foreach ($tool in @("node", "pnpm")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Host "$tool is not installed. The studio interface needs Node.js 22+ and pnpm 10+ to be built." -ForegroundColor Red
        exit 1
    }
}
Write-Host "Node $(node --version), pnpm $(pnpm --version)"

pnpm install --frozen-lockfile
if ($LASTEXITCODE -ne 0) { Write-Host "Installing the frontend dependencies failed." -ForegroundColor Red; exit 1 }
if (-not $SkipChecks) {
    pnpm run typecheck
    if ($LASTEXITCODE -ne 0) { Write-Host "Type check failed." -ForegroundColor Red; exit 1 }
}
pnpm exec vite build
if ($LASTEXITCODE -ne 0) { Write-Host "The build failed." -ForegroundColor Red; exit 1 }
Write-Host "Built: $(Join-Path (Get-Location) 'dist'). Start the studio with .\run-web.ps1" -ForegroundColor Green
