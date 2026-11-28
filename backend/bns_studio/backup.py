"""Backups that never delete or overwrite anything.

legacy_snapshot: the legacy data (experiments, runs, validation, datasets, configuration, built scenes and the
path-gain cache) into one zip archive with a manifest of every file's size and SHA-256, then re-reads the
archive and checks every entry against the manifest. database_backup: a consistent copy of the studio database
through SQLite's online backup API (safe while the server runs; a copied WAL file would not be).

  uv run python -m bns_studio.backup legacy [--out DIR]
  uv run python -m bns_studio.backup database [--out DIR]

Excluded on purpose: data/raw (immutable, hashed and in git), data/cache/drjit (compiled kernels, rebuilt) and
data/cache/work (work folders of running traces).
"""

from __future__ import annotations

import hashlib
import json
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


if __name__ == "__main__":
    import argparse

    from bns.runtime import PROJECT_ROOT
    from bns_studio.settings import Settings

    ap = argparse.ArgumentParser(prog="bns_studio.backup")
    ap.add_argument("what", choices=["legacy", "database"])
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "outputs" / "studio" / "backups")
    args = ap.parse_args()
    if args.what == "legacy":
        m = legacy_snapshot(PROJECT_ROOT, args.out)
        print(f"{m['archive']}: {len(m['files'])} files, {m['total_bytes'] / 1e6:.1f} MB, verified")
    else:
        print(database_backup(Settings.from_env().database_path, args.out))
