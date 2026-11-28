"""Backup and recovery: the database (online backup) and the experiments, listed and verified; a restore refuses
while a studio server uses the database, keeps whatever it replaces, and gives back exactly the backed-up state.
Temporary roots only."""

from __future__ import annotations

import hashlib
import json

import pytest
from archive_tree import project_root
from sqlalchemy import select

from bns_studio import backup as bk
from bns_studio.database import Database
from bns_studio.database import models as m


def tree(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def rows(db):
    with db.session() as s:
        return sorted((e.legacy_id, e.name, e.revision) for e in s.scalars(select(m.Experiment)))


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_EXPERIMENTS_DIR", raising=False)
    root, db, _store = project_root(tmp_path / "a")
    deleted = root / "outputs" / "experiments" / ".deleted"
    deleted.mkdir()
    (deleted / "old.20261127T000000Z.json").write_text('{"experiment_id": "old"}', encoding="utf-8")
    return root, db, tmp_path / "a" / "studio"


def test_a_backup_holds_the_database_and_every_experiment_file_and_verifies(studio):
    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    folder = data / "backups" / record["name"]
    assert (folder / "BACKUP.json").is_file() and record["verified"] is True
    assert record["database"]["integrity"] == "ok" and record["database"]["schema_revision"]
    names = {f["path"] for f in record["experiments"]["files"]}
    assert "demo-research-baseline-network.json" in names and ".deleted/old.20261127T000000Z.json" in names
    assert [b["name"] for b in bk.list_backups(data / "backups")] == [record["name"]]
    assert bk.verify_backup(folder)["ok"] is True
    with open(folder / "bns.sqlite", "r+b") as f:                     # a damaged copy is found, not repaired
        f.seek(200)
        f.write(b"\x00garbage\x00")
    assert bk.verify_backup(folder)["ok"] is False


def test_restore_refuses_while_a_server_uses_the_database(studio, monkeypatch):
    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    monkeypatch.setattr(bk, "_server_holding", lambda path: {"pid": 4242, "process_started_utc": "x"})
    with pytest.raises(bk.BackupError) as e:
        bk.restore(data / "backups" / record["name"], db.path, root / "outputs" / "experiments", data / "backups")
    assert "server" in str(e.value)


def test_back_up_change_restore_gives_the_same_state_and_keeps_what_it_replaced(studio):
    root, db, data = studio
    exps = root / "outputs" / "experiments"
    record = bk.studio_backup(db.path, exps, data / "backups")
    files_then, rows_then = tree(exps), rows(db)
    # change: an edited experiment, a new one, a database edit
    demo = exps / "demo-research-baseline-network.json"
    d = json.loads(demo.read_text(encoding="utf-8"))
    d["name"] = "edited after the backup"
    demo.write_text(json.dumps(d), encoding="utf-8")
    (exps / "new-after-backup.json").write_text('{"experiment_id": "new-after-backup"}', encoding="utf-8")
    with db.session() as s:
        s.scalar(select(m.Experiment)).name = "renamed in the database"
    assert tree(exps) != files_then and rows(db) != rows_then
    db.dispose()
    report = bk.restore(data / "backups" / record["name"], db.path, exps, data / "backups")
    assert tree(exps) == files_then
    restored = Database(db.path)
    assert rows(restored) == rows_then
    kept = data / "backups" / report["kept"]                          # nothing replaced is lost
    assert (kept / "experiments" / "new-after-backup.json").is_file()
    assert json.loads((kept / "experiments" / "demo-research-baseline-network.json").read_text())["name"] == \
        "edited after the backup"
    assert (kept / "database" / db.path.name).is_file()
    restored.dispose()
