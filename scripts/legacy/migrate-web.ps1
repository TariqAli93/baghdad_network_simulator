<#
.SYNOPSIS
  Import the legacy data (experiments, runs, scenes, cache index, ...) into the Local Web Studio database.

.DESCRIPTION
  Non-destructive and idempotent: legacy files are only read (never written, renamed or deleted), files imported
  before are skipped, a changed run or scene is reported and never merged, and an experiment changed in the
  studio since its import is left alone. If the database already exists it is copied first with SQLite's online
  backup API (bns_studio.backup.database_backup) into the "backups" folder beside it; then the import runs and
  the report's paths are printed (<database folder>\migrations\<id>.md and .json). While a studio server uses the
  database the import refuses to run (exit code 2): start it from the Projects screen instead, or stop the server.
  A dry run imports into a temporary copy and keeps only the report.
.EXAMPLE
  .\scripts\legacy\migrate-web.ps1
  .\scripts\legacy\migrate-web.ps1 -DryRun
  .\scripts\legacy\migrate-web.ps1 -Database outputs\studio\phase2\migration-check.sqlite
#>
param([switch]$DryRun, [string]$Database = "")
$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location -Path $repoRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "The Python environment is missing. Run setup.ps1 (or '1 - Install.cmd') first." -ForegroundColor Red
    exit 1
}
& $python -c "import sqlalchemy, alembic, bns_studio" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "The studio backend is not installed in .venv. Run 'uv sync' (or setup.ps1) first." -ForegroundColor Red
    exit 1
}

if ($Database) {
    if (-not [System.IO.Path]::IsPathRooted($Database)) { $Database = Join-Path $repoRoot $Database }
    $db = [System.IO.Path]::GetFullPath($Database)
} else {
    $db = (& $python -c "from bns_studio.settings import Settings; print(Settings.from_env().database_path)").Trim()
}

if ((Test-Path $db) -and -not $DryRun) {
    $backups = Join-Path (Split-Path -Parent $db) "backups"
    Write-Host "Backing up the database before the import ..."
    $copy = & $python -c "import sys; from pathlib import Path; from bns_studio.backup import database_backup; print(database_backup(Path(sys.argv[1]), Path(sys.argv[2])))" $db $backups
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The database backup failed; nothing was imported." -ForegroundColor Red
        exit 1
    }
    Write-Host "Backup: $copy"
}

$importArgs = @("-m", "bns_studio.migration", "import", "--db", $db)
if ($DryRun) { $importArgs += "--dry-run" }
& $python @importArgs
$code = $LASTEXITCODE
if ($code -eq 2) { Write-Host "Nothing was imported: the database is in use (see above)." -ForegroundColor Yellow }
elseif ($code -ne 0) { Write-Host "The import did not complete; see the report above." -ForegroundColor Red }
exit $code
