"""Backups that never delete or overwrite anything.

legacy_snapshot: the legacy data (experiments, runs, validation, datasets, configuration, built scenes and the
path-gain cache) into one zip archive with a manifest of every file's size and SHA-256, then re-reads the
archive and checks every entry against the manifest. database_backup: a consistent copy of the studio database
through SQLite's online backup API (safe while the server runs; a copied WAL file would not be).

  uv run python -m bns_studio.backup legacy [--out DIR]
  uv run python -m bns_studio.backup database [--out DIR]
  uv run python -m bns_studio.backup studio | list | verify NAME | restore NAME [--out DIR]

studio_backup: the database (online backup) and every experiment file, with a verified manifest; restore puts one
back with the studio server stopped (it refuses while a server, an import, a job or any other Python process
uses the database) and keeps whatever it replaces in <out>/pre-restore-<UTC>/ with its journal RESTORE.json (see
the section "studio backups" below).

Excluded on purpose: data/raw (immutable, hashed and in git), data/cache/drjit (compiled kernels, rebuilt) and
data/cache/work (work folders of running traces).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path

LEGACY = ("outputs/experiments", "outputs/runs", "outputs/validation", "outputs/datasets", "outputs/roadmap",
          "outputs/app_runs", "outputs/atmosphere", "configs", "data/scenes", "data/cache/pathgain", "validation")


class BackupError(RuntimeError):
    pass


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def _new_file(path: Path) -> Path:
    if path.exists():
        raise BackupError(f"{path} exists; a backup never overwrites a file")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def legacy_snapshot(root: Path, out_dir: Path, folders: tuple[str, ...] = LEGACY) -> dict:
    """Archive the legacy data; returns the manifest (also written beside the archive)."""
    root = Path(root).resolve()
    stamp = _stamp()
    archive = _new_file(Path(out_dir) / f"legacy-{stamp}.zip")
    manifest_path = _new_file(Path(out_dir) / f"legacy-{stamp}.manifest.json")
    files = []
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for folder in folders:
            base = root / folder
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if not p.is_file() or p.is_symlink():
                    continue
                rel = p.relative_to(root).as_posix()
                files.append({"path": rel, "bytes": p.stat().st_size, "sha256": _sha256(p)})
                z.write(p, rel)
    manifest = {"created_utc": stamp, "root": str(root), "archive": archive.name, "folders": list(folders),
                "files": files, "total_bytes": sum(f["bytes"] for f in files)}
    # verification: every entry read back from the archive has the recorded checksum
    with zipfile.ZipFile(archive) as z:
        names = set(z.namelist())
        for f in files:
            if f["path"] not in names:
                raise BackupError(f"{f['path']} missing from the archive")
            h = hashlib.sha256()
            with z.open(f["path"]) as data:
                while block := data.read(1 << 20):
                    h.update(block)
            if h.hexdigest() != f["sha256"]:
                raise BackupError(f"{f['path']}: checksum differs in the archive")
    manifest["verified"] = True
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def _claim(path: Path) -> Path:
    """Create `path`, or `<stem>-2<suffix>`, `-3`, ... when it exists (two backups in one second): exclusively,
    so a backup never overwrites a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        candidate = path if n == 1 else path.with_name(f"{path.stem}-{n}{path.suffix}")
        try:
            with open(candidate, "xb"):
                return candidate
        except FileExistsError:
            continue
    raise BackupError(f"no free backup name next to {path}")


def database_backup(db_path: Path, out_dir: Path) -> Path:
    """A consistent copy of a live SQLite database (online backup API), then an integrity check of the copy."""
    if not Path(db_path).exists():
        raise BackupError(f"no database at {db_path}")
    target = _claim(Path(out_dir) / f"{Path(db_path).stem}-{_stamp()}.sqlite")
    src = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("the copy fails PRAGMA integrity_check")
    finally:
        dst.close()
        src.close()
    return target


# ---------------------------------------------------------------- studio backups: the database and the experiments
# A studio backup is a folder <out>/backup-<UTC>/ with
#   bns.sqlite        a consistent copy of the live database (SQLite online backup API), integrity-checked
#   experiments.zip   every experiment file (including .deleted/), the authoritative store of the experiments
#   BACKUP.json       both files' size and SHA-256, every experiment file's SHA-256, the schema revision
# Restore (command line only, with the studio stopped: it refuses while a server, an import, a job or another
# Python process uses the database; RESTORE.json is its journal, written first)
# moves whatever it replaces into <out>/pre-restore-<UTC>/ (the database and its WAL files, experiment files that
# differ from or are absent in the backup) and then puts the backed-up files in place: nothing is deleted.

def _online_copy(db_path: Path, target: Path) -> str:
    src = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if result != "ok":
        raise BackupError("the copy fails PRAGMA integrity_check")
    return result


def _schema_revision(db_file: Path) -> str | None:
    con = sqlite3.connect(f"file:{Path(db_file).as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT version_num FROM alembic_version").fetchone()
        return row[0] if row else None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def _claim_folder(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        candidate = path if n == 1 else path.with_name(f"{path.name}-{n}")
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise BackupError(f"no free folder name next to {path}")


def _experiment_files(folder: Path) -> list[Path]:
    folder = Path(folder)
    return sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()) if folder.is_dir() else []


def studio_backup(db_path: Path, experiments_dir: Path, out_dir: Path) -> dict:
    """Back up the database and the experiment files into a new folder, verify it, return its record."""
    if not Path(db_path).exists():
        raise BackupError(f"no database at {Path(db_path).name}")
    folder = _claim_folder(Path(out_dir) / f"backup-{_stamp()}")
    db_copy = folder / "bns.sqlite"
    integrity = _online_copy(db_path, db_copy)
    files = []
    with zipfile.ZipFile(folder / "experiments.zip", "x", compression=zipfile.ZIP_DEFLATED) as z:
        for p in _experiment_files(experiments_dir):
            rel = p.relative_to(experiments_dir).as_posix()
            data = p.read_bytes()
            files.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            z.writestr(rel, data)
    record = {"name": folder.name, "created_utc": _stamp(), "format": "bns-studio-backup", "version": 1,
              "database": {"file": "bns.sqlite", "bytes": db_copy.stat().st_size, "sha256": _sha256(db_copy),
                           "integrity": integrity, "schema_revision": _schema_revision(db_copy),
                           "source": Path(db_path).name},
              "experiments": {"file": "experiments.zip", "bytes": (folder / "experiments.zip").stat().st_size,
                              "sha256": _sha256(folder / "experiments.zip"), "files": files,
                              "source": Path(experiments_dir).name},
              "restore": "uv run python -m bns_studio.backup restore " + folder.name + " (stop the studio first)"}
    (folder / "BACKUP.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    check = verify_backup(folder)
    if not check["ok"]:
        raise BackupError(f"the backup did not verify: {check['problems']}")
    record["verified"] = True
    (folder / "BACKUP.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return record


def verify_backup(folder: Path) -> dict:
    """Both files against their recorded SHA-256, every experiment entry, and PRAGMA integrity_check of the copy."""
    folder = Path(folder)
    problems = []
    try:
        record = json.loads((folder / "BACKUP.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"ok": False, "problems": [f"BACKUP.json: {type(exc).__name__}"]}
    for part in ("database", "experiments"):
        info = record.get(part) or {}
        path = folder / str(info.get("file"))
        if not path.is_file():
            problems.append(f"{info.get('file')} missing")
        elif _sha256(path) != info.get("sha256"):
            problems.append(f"{info.get('file')}: SHA-256 differs")
    if not problems:
        try:
            con = sqlite3.connect(f"file:{(folder / 'bns.sqlite').as_posix()}?mode=ro", uri=True)
            try:
                result = con.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                con.close()
            if result != "ok":
                problems.append(f"bns.sqlite: integrity_check {result}")
        except sqlite3.Error as exc:
            problems.append(f"bns.sqlite: {exc}")
        with zipfile.ZipFile(folder / "experiments.zip") as z:
            listed = {f["path"]: f["sha256"] for f in record["experiments"].get("files") or []}
            if set(z.namelist()) != set(listed):
                problems.append("experiments.zip: entries differ from BACKUP.json")
            for name in set(z.namelist()) & set(listed):
                if hashlib.sha256(z.read(name)).hexdigest() != listed[name]:
                    problems.append(f"experiments.zip/{name}: SHA-256 differs")
    return {"ok": not problems, "problems": problems, "name": folder.name}


def list_backups(out_dir: Path) -> list[dict]:
    """Studio backups under out_dir, newest first (their recorded state; verify one with verify_backup)."""
    out = []
    for path in sorted(Path(out_dir).glob("backup-*/BACKUP.json"), reverse=True):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"name": path.parent.name, "created_utc": record.get("created_utc"),
                    "database_bytes": (record.get("database") or {}).get("bytes"),
                    "schema_revision": (record.get("database") or {}).get("schema_revision"),
                    "experiments": len((record.get("experiments") or {}).get("files") or []),
                    "verified": record.get("verified", False), "restore": record.get("restore")})
    return out


def _server_holding(db_path: Path) -> dict | None:
    from bns_studio.database import Database
    from bns_studio.jobs.supervisor import server_holding

    if not Path(db_path).exists():
        return None
    db = Database(db_path)
    try:
        return server_holding(db)
    finally:
        db.dispose()


def _alive(pid: int, started_utc: str | None) -> bool:
    """`pid` names a live process started at `started_utc` (within 30 s; a reused pid is not that process)."""
    import psutil

    try:
        proc = psutil.Process(int(pid))
        if not started_utc:
            return proc.is_running()
        return abs(proc.create_time() - datetime.fromisoformat(started_utc).timestamp()) < 30
    except (psutil.Error, ValueError, OverflowError):
        return False


def _live_jobs(db_path: Path) -> list[dict]:
    """Jobs recorded as running or cancelling whose process is alive (a simulation writes the database)."""
    if not Path(db_path).exists():
        return []
    con = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT id, pid, process_started_utc FROM jobs WHERE state IN ('running', 'cancelling') "
                           "AND pid IS NOT NULL").fetchall()
    except sqlite3.Error:                           # no schema yet: no job
        rows = []
    finally:
        con.close()
    return [{"job": job, "pid": pid} for job, pid, started in rows if _alive(pid, started)]


def _processes_using(db_path: Path) -> list[dict]:
    """Python processes (the studio's servers, workers and command-line tools) other than this one that have the
    database or its -wal / -shm file open."""
    import psutil

    names = {os.path.normcase(str(Path(db_path).resolve()) + s) for s in ("", "-wal", "-shm")}
    out = []
    for proc in psutil.process_iter(["pid", "name"]):
        if proc.pid == os.getpid() or not str(proc.info.get("name") or "").lower().startswith("python"):
            continue
        try:
            if any(os.path.normcase(f.path) in names for f in proc.open_files()):
                out.append({"pid": proc.pid, "name": proc.info.get("name")})
        except (psutil.Error, OSError):
            continue
    return out


def _journal(path: Path, report: dict) -> None:
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(json.dumps(report, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def restore(backup_folder: Path, db_path: Path, experiments_dir: Path, keep_dir: Path) -> dict:
    """Put a verified backup in place with the studio stopped; what it replaces goes to keep_dir/pre-restore-<UTC>.

    Refused (nothing moved) while a studio server holds the database's lease, another process holds the import lock
    (bns_studio.migration.lock, held here for the whole restore), a job's process is alive, or any other Python
    process has the database open. The journal (RESTORE.json, state "started") is written before anything moves and
    after every step; a failure is recorded in it (state "failed", the error, what was moved aside)."""
    from bns_studio.migration import lock

    backup_folder, db_path, experiments_dir = Path(backup_folder), Path(db_path), Path(experiments_dir)
    holder = _server_holding(db_path)
    if holder is not None:
        raise BackupError(f"a studio server (process {holder.get('pid')}) uses the database: stop it first")
    check = verify_backup(backup_folder)
    if not check["ok"]:
        raise BackupError(f"the backup does not verify: {check['problems']}")
    try:
        held = lock.import_lock(db_path, wait=0)
        held.__enter__()
    except lock.ImportBusy as exc:
        raise BackupError(f"another process imports into the database ({exc}): wait for it to finish") from exc
    try:
        jobs = _live_jobs(db_path)
        if jobs:
            raise BackupError(f"a job's process is alive ({', '.join(str(j['pid']) for j in jobs)}): stop the "
                              "studio and its jobs first")
        users = _processes_using(db_path)
        if users:
            raise BackupError(f"another process has the database open ({', '.join(str(u['pid']) for u in users)}):"
                              " stop the studio first")
        return _restore(backup_folder, db_path, experiments_dir, keep_dir)
    finally:
        held.__exit__(None, None, None)


def _restore(backup_folder: Path, db_path: Path, experiments_dir: Path, keep_dir: Path) -> dict:
    record = json.loads((backup_folder / "BACKUP.json").read_text(encoding="utf-8"))
    kept = _claim_folder(Path(keep_dir) / f"pre-restore-{_stamp()}")
    moved: list[str] = []
    report = {"state": "started", "restored": backup_folder.name, "started_utc": _stamp(), "kept": kept.name,
              "moved_aside": moved, "schema_revision": record["database"].get("schema_revision")}
    journal = kept / "RESTORE.json"
    _journal(journal, report)                                # before anything moves
    try:
        (kept / "database").mkdir()
        for suffix in ("", "-wal", "-shm"):
            p = db_path.with_name(db_path.name + suffix)
            if p.exists():
                os.replace(p, kept / "database" / p.name)
                moved.append(f"database/{p.name}")
                _journal(journal, report)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        partial = db_path.with_name(db_path.name + ".restoring")
        shutil.copyfile(backup_folder / "bns.sqlite", partial)
        os.replace(partial, db_path)
        report["database_restored"] = True
        _journal(journal, report)
        wanted = {f["path"]: f["sha256"] for f in record["experiments"]["files"]}
        for p in _experiment_files(experiments_dir):
            rel = p.relative_to(experiments_dir).as_posix()
            if wanted.get(rel) != _sha256(p):
                target = kept / "experiments" / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(p, target)
                moved.append(f"experiments/{rel}")
                _journal(journal, report)
        with zipfile.ZipFile(backup_folder / "experiments.zip") as z:
            for rel in wanted:
                target = experiments_dir / rel
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(rel))
    except BaseException as exc:
        report.update(state="failed", error=f"{type(exc).__name__}: {exc}", failed_utc=_stamp())
        _journal(journal, report)
        raise
    report.update(state="completed", restored_utc=_stamp())
    _journal(journal, report)
    return report


if __name__ == "__main__":
    import argparse
    import sys

    from bns.app import experiments as xp
    from bns.runtime import PROJECT_ROOT
    from bns_studio.settings import Settings

    ap = argparse.ArgumentParser(prog="bns_studio.backup")
    ap.add_argument("what", choices=["legacy", "database", "studio", "list", "verify", "restore"])
    ap.add_argument("name", nargs="?", help="verify / restore: the backup folder name (backup-<UTC>)")
    ap.add_argument("--out", type=Path, default=None, help="backup folder (default: <studio data>/backups)")
    args = ap.parse_args()
    settings = Settings.from_env()
    out = args.out or settings.data_dir / "backups"
    if args.what == "legacy":
        m = legacy_snapshot(PROJECT_ROOT, out)
        print(f"{m['archive']}: {len(m['files'])} files, {m['total_bytes'] / 1e6:.1f} MB, verified")
    elif args.what == "database":
        print(database_backup(settings.database_path, out))
    elif args.what == "studio":
        r = studio_backup(settings.database_path, xp.folder(PROJECT_ROOT), out)
        print(f"{r['name']}: database {r['database']['bytes'] / 1e6:.1f} MB, {len(r['experiments']['files'])} "
              "experiment files, verified")
    elif args.what == "list":
        for b in list_backups(out):
            print(f"{b['name']}  schema {b['schema_revision']}  {b['experiments']} experiment files  "
                  f"{'verified' if b['verified'] else 'not verified'}")
    elif not args.name or not args.name.startswith("backup-") or "/" in args.name or "\\" in args.name:
        sys.exit("name the backup folder: backup-<UTC>")
    elif args.what == "verify":
        print(json.dumps(verify_backup(out / args.name), indent=1))
    else:
        try:
            print(json.dumps(restore(out / args.name, settings.database_path, xp.folder(PROJECT_ROOT), out),
                             indent=1))
        except BackupError as exc:
            sys.exit(f"restore refused: {exc}")
