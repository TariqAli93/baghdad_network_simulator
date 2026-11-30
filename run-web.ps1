# Compatibility alias for existing developer commands. All normal startup logic lives in run.ps1.
param([int]$Port = 8600, [switch]$NoBrowser)
& (Join-Path $PSScriptRoot "run.ps1") @PSBoundParameters
exit $LASTEXITCODE
