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


# ---------------------------------------------------------------- Phase 5 review: who else uses the database
def _hold(code: str, *args: str):
    """A separate Python process running `code` until killed; returns it once it printed "ready"."""
    import subprocess
    import sys

    p = subprocess.Popen([sys.executable, "-c", code, *args], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "ready"
    return p


def _restore(studio, record):
    root, db, data = studio
    db.dispose()
    return bk.restore(data / "backups" / record["name"], db.path, root / "outputs" / "experiments", data / "backups")


def _untouched(studio, before):
    root, db, data = studio
    assert tree(root / "outputs" / "experiments") == before
    assert not list((data / "backups").glob("pre-restore-*"))


def test_restore_refuses_while_another_process_holds_the_import_lock(studio):
    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    before = tree(root / "outputs" / "experiments")
    code = ("import sys, time; from pathlib import Path; from bns_studio.migration import lock; "
            "cm = lock.import_lock(Path(sys.argv[1]), wait=5); cm.__enter__(); print('ready', flush=True); "
            "time.sleep(60)")
    p = _hold(code, str(db.path))
    try:
        with pytest.raises(bk.BackupError) as e:
            _restore(studio, record)
    finally:
        p.kill()
        p.wait()
    assert "import" in str(e.value)
    _untouched(studio, before)


def test_restore_refuses_while_another_process_has_the_database_open(studio):
    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    before = tree(root / "outputs" / "experiments")
    code = ("import sqlite3, sys, time; c = sqlite3.connect(sys.argv[1]); "
            "c.execute('select count(*) from experiments').fetchall(); print('ready', flush=True); time.sleep(60)")
    p = _hold(code, str(db.path))
    try:
        with pytest.raises(bk.BackupError) as e:
            _restore(studio, record)
    finally:
        p.kill()
        p.wait()
    assert "has the database open" in str(e.value)
    _untouched(studio, before)


def test_restore_refuses_while_a_job_process_is_alive(studio):
    from datetime import UTC, datetime

    import psutil

    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    p = _hold("import time; print('ready', flush=True); time.sleep(60)")
    try:
        started = datetime.fromtimestamp(psutil.Process(p.pid).create_time(), UTC).isoformat()
        with db.session() as s:
            s.add(m.Job(kind="workspace_run", state="running", request={}, input_hash="0" * 64, pid=p.pid,
                        process_started_utc=started))
        with pytest.raises(bk.BackupError) as e:
            _restore(studio, record)
    finally:
        p.kill()
        p.wait()
    assert "job" in str(e.value)


def test_the_restore_journal_is_written_first_and_records_a_failure(studio, monkeypatch):
    """RESTORE.json exists before anything moves; a failure half-way is recorded (state failed) with what was moved
    aside, which stays in the pre-restore folder (nothing lost)."""
    root, db, data = studio
    record = bk.studio_backup(db.path, root / "outputs" / "experiments", data / "backups")
    seen = []
    real = bk.os.replace

    def watched(src, dst):
        if str(dst).endswith("RESTORE.json"):                   # the journal's own atomic write
            return real(src, dst)
        journal = list((data / "backups").glob("pre-restore-*/RESTORE.json"))
        seen.append(json.loads(journal[0].read_text(encoding="utf-8"))["state"] if journal else None)
        return real(src, dst)

    def broken(*args, **kwargs):
        raise OSError("fixture: disk full while copying the backup")
    monkeypatch.setattr(bk.os, "replace", watched)
    monkeypatch.setattr(bk.shutil, "copyfile", broken)
    with pytest.raises(OSError):
        _restore(studio, record)
    assert seen and seen[0] == "started"                       # the journal existed before the first move
    kept = next((data / "backups").glob("pre-restore-*"))
    journal = json.loads((kept / "RESTORE.json").read_text(encoding="utf-8"))
    assert journal["state"] == "failed" and "disk full" in journal["error"]
    assert f"database/{db.path.name}" in journal["moved_aside"]
    assert (kept / "database" / db.path.name).is_file()
