"""uv run python -m bns_studio.migration import [--dry-run] [--db PATH] [--root DIR] [--backup-dir DIR]

Imports the legacy data into the studio database (non-destructive, idempotent; bns_studio.migration.importer) and
prints the report's paths. The default database is the studio's (outputs/studio/bns.sqlite, BNS_STUDIO_DATA moves
it); reports go to <the database's folder>/migrations/. --dry-run imports into a temporary copy of the database
and keeps only the report. migrate-web.ps1 backs the database up first.

Exit code: 0 when the import completed (conflicts, unsupported records and warnings are reported, not failures),
1 when it failed or was interrupted.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bns_studio.migration", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import", help="import the legacy data into the studio database")
    imp.add_argument("--dry-run", action="store_true", help="import into a temporary copy; keep only the report")
    imp.add_argument("--db", type=Path, default=None, help="the database file (default: the studio's)")
    imp.add_argument("--root", type=Path, default=None, help="the project root (default: this repository)")
    imp.add_argument("--backup-dir", type=Path, default=None,
                     help="back an existing database up into this folder before importing")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from bns.runtime import PROJECT_ROOT
    from bns_studio.database import Database, upgrade
    from bns_studio.migration.importer import run_import
    from bns_studio.settings import Settings

    db_path = (args.db or Settings.from_env().database_path).resolve()
    root = (args.root or PROJECT_ROOT).resolve()
    db = Database(db_path)
    try:
        if not args.dry_run:
            upgrade(db, db_path.parent / "backups")
        report = run_import(root, db, db_path.parent / "migrations", dry_run=args.dry_run, backup_dir=args.backup_dir)
    finally:
        db.dispose()
    snap = report.snapshot(checksums=False)
    print(f"Legacy import {report.migration_id}: {report.state}{' (dry run)' if report.dry_run else ''} "
          f"in {report.seconds or 0:.1f} s")
    for outcome in ("imported", "updated", "skipped"):
        if snap[outcome]:
            print(f"  {outcome}: " + ", ".join(f"{k} {v}" for k, v in sorted(snap[outcome].items())))
    print(f"  conflicts {len(snap['conflicts'])}, unsupported {len(snap['unsupported'])}, "
          f"errors {len(snap['errors'])}, missing artifacts {len(snap['missing_artifacts'])}, "
          f"warnings {len(snap['warnings'])}")
    folder = db_path.parent / "migrations"
    print(f"Report: {folder / (report.migration_id + '.md')}")
    print(f"        {folder / (report.migration_id + '.json')}")
    return 0 if report.state == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
