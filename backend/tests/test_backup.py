from __future__ import annotations

import json
import sqlite3
import zipfile

import pytest

from bns_studio.backup import BackupError, database_backup, legacy_snapshot


def test_legacy_snapshot_archives_verifies_and_never_overwrites(tmp_path):
    root = tmp_path / "repo"
    (root / "outputs" / "experiments").mkdir(parents=True)
    (root / "outputs" / "experiments" / "a.json").write_text('{"x": 1}', encoding="utf-8")
    (root / "configs").mkdir()
    (root / "configs" / "c.yaml").write_bytes(b"k: v\n")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    m = legacy_snapshot(root, tmp_path / "backups")
    assert m["verified"] and {f["path"] for f in m["files"]} == {"outputs/experiments/a.json", "configs/c.yaml"}
    with zipfile.ZipFile(tmp_path / "backups" / m["archive"]) as z:
        assert z.read("configs/c.yaml") == b"k: v\n"
    recorded = json.loads((tmp_path / "backups" / m["archive"].replace(".zip", ".manifest.json")).read_text())
    assert recorded["files"] == m["files"]
    # the sources are untouched
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_database_backup_is_a_consistent_copy(tmp_path):
    db = tmp_path / "bns.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE t (v INTEGER)")
        c.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(100)])
    copy = database_backup(db, tmp_path / "backups")
    with sqlite3.connect(copy) as c:
        assert c.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 100
    with pytest.raises(BackupError):
        database_backup(tmp_path / "missing.sqlite", tmp_path / "backups")
