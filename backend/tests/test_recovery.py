"""Recovery and concurrency of the Phase 2 services (review findings, 2026-11-28): one import per database across
processes, imports a killed process left `running`, the command line beside a live server, completed jobs whose
run was never linked, and a cancel that never takes effect."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import migration_tree as mt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from studio_data import TOKEN
from test_jobs_manager import CURRENT, PLAN, WORKLOAD, FakeRuns, request

from bns.app import control
from bns_studio.database import Database, upgrade
from bns_studio.database.models import Job, Run, utcnow
from bns_studio.jobs import JobManager, Supervisor
from bns_studio.jobs import supervisor as supmod
from bns_studio.main import create_app
from bns_studio.migration import importer, lock
from bns_studio.migration.__main__ import main as migration_cli
from bns_studio.migration.report import Report, list_reports
from bns_studio.settings import Settings


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


# ------------------------------------------------------------------ the import lock
HOLD = """import sys, time
from pathlib import Path
from bns_studio.migration.lock import import_lock
with import_lock(Path(sys.argv[1])):
    print("held", flush=True)
    time.sleep(60)
"""


def test_the_import_lock_is_exclusive_across_processes_and_released_when_one_dies(tmp_path):
    path = tmp_path / "bns.sqlite"
    proc = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "held"
        assert lock.busy(path)
        with pytest.raises(lock.ImportBusy):
            with lock.import_lock(path, wait=0.3):
                pass
    finally:
        proc.kill()                                   # a killed holder: the OS releases the lock
        proc.wait(10)
    # Windows releases a dead process's locks asynchronously ("depends upon available system resources",
    # LockFileEx documentation): it is free within seconds, not necessarily at once
    deadline = time.monotonic() + 10
    while lock.busy(path) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not lock.busy(path)
    with lock.import_lock(path), lock.import_lock(path):    # threads of one process share it
        assert not lock.busy(path)


# ------------------------------------------------------------------ imports a killed process left running
def _settings(tree: Path, tmp_path: Path) -> Settings:
    return Settings(root=tree, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)


def test_an_import_left_running_is_marked_interrupted_and_started_again(tmp_path, monkeypatch):
    tree = mt.build(tmp_path)
    settings = _settings(tree, tmp_path)
    stale = Report(migration_id="01a22000-0000-7000-8000-000000000001", root=str(tree),
                   database=str(settings.database_path))
    stale.write(settings.data_dir / "migrations")               # what a server killed mid-import leaves
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "1")
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as client:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            items = client.get("/api/v1/migration/imports").json()
            if len(items) == 2 and items[0]["state"] != "running":
                break
            time.sleep(0.2)
        report = client.get(f"/api/v1/migration/imports/{stale.migration_id}").json()
        newest = client.get(f"/api/v1/migration/imports/{items[0]['migration_id']}").json()
    assert report["state"] == "interrupted" and any("stopped before it finished" in w for w in report["warnings"])
    assert newest["state"] == "completed" and newest["migration_id"] != stale.migration_id
    assert newest["root"] == "." and not Path(newest["database"]).is_absolute()     # no absolute paths shown
    assert all(not Path(p).is_absolute() for p in newest["report_files"])


def test_a_running_report_is_on_disk_before_the_import_does_anything(tmp_path, monkeypatch):
    tree = mt.build(tmp_path)
    settings = _settings(tree, tmp_path)
    seen = {}

    def observe(root, db, reports_dir, *, report, **kw):
        seen["states"] = [d["state"] for d in list_reports(reports_dir)]
        report.state = "completed"
        report.write(reports_dir)
        return report
    monkeypatch.setattr(importer, "run_import", observe)
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as client:
        mid = client.post("/api/v1/migration/import", headers={"X-CSRF-Token": TOKEN}, json={}).json()["migration_id"]
        deadline = time.monotonic() + 30
        while "states" not in seen and time.monotonic() < deadline:
            time.sleep(0.05)
        assert client.get(f"/api/v1/migration/imports/{mid}").json()["state"] == "completed"
    assert seen["states"] == ["running"]


def test_an_import_refuses_while_another_process_imports(tmp_path, monkeypatch):
    tree = mt.build(tmp_path)
    settings = _settings(tree, tmp_path)
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as client:
        proc = subprocess.Popen([sys.executable, "-c", HOLD, str(settings.database_path)], stdout=subprocess.PIPE,
                                text=True)
        try:
            assert proc.stdout.readline().strip() == "held"
            r = client.post("/api/v1/migration/import", headers={"X-CSRF-Token": TOKEN}, json={})
            assert r.status_code == 409 and r.json()["error"]["code"] == "migration_running"
        finally:
            proc.kill()
            proc.wait(10)


# ------------------------------------------------------------------ the command line beside a live server
def test_the_command_line_refuses_a_database_a_live_server_uses(db, monkeypatch, capsys):
    with db.engine.begin() as c:
        c.execute(text("INSERT INTO app_settings (key, value, updated_at) VALUES (:k, :v, :t)"),
                  {"k": supmod.LOCK_KEY, "v": json.dumps({"owner": "server", "pid": 4242, "beat": 0,
                                                           "process_started_utc": "2026-11-28T00:00:00+00:00"}),
                   "t": utcnow()})
    monkeypatch.setattr(control, "_alive", lambda pid, started: int(pid) == 4242)
    revision_before = db.engine.connect().exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    assert migration_cli(["import", "--db", str(db.path), "--root", str(db.path.parent)]) == 2
    assert "uses" in capsys.readouterr().err
    monkeypatch.setattr(control, "_alive", lambda pid, started: False)          # the server has stopped
    assert supmod.server_holding(db) is None
    from bns_studio.database.engine import head_revision
    assert revision_before == head_revision()


# ------------------------------------------------------------------ completed jobs never linked
def test_completed_jobs_without_a_linked_run_are_imported_at_start(db, tmp_path, monkeypatch):
    folder = tmp_path / "outputs" / "runs" / "development" / "multi_site-a-ws-20261128T000000Z"
    folder.mkdir(parents=True)
    with db.session() as s:
        run = Run(run_key=folder.name, kind="multi_site", source="workspace", manifest_generation="workspace",
                  mode_folder="development", path=f"outputs/runs/development/{folder.name}", manifest={},
                  manifest_sha256="0")
        s.add(run)
        s.flush()
        run_id = run.id
        s.add(Job(kind="workspace_run", state="completed", request={}, input_hash="a", output_run_key=folder.name))
        s.add(Job(kind="workspace_run", state="completed", request={}, input_hash="b", output_run_key="gone-folder"))
        s.add(Job(kind="workspace_run", state="completed", request={}, input_hash="c", output_run_key="../x"))
    calls = []

    def fake_import_run(d, root, run_folder):
        calls.append(Path(run_folder))
        return run_id
    monkeypatch.setattr(importer, "import_run", fake_import_run)
    sup = Supervisor(JobManager(db, tmp_path, owner="t"))
    sup.tick()
    with db.session() as s:
        linked = {j.output_run_key: j.run_id for j in s.query(Job)}
    assert linked == {folder.name: run_id, "gone-folder": None, "../x": None} and calls == [folder]
    sup.tick()
    sup.link_pending()
    assert calls == [folder]                                    # once per job and process


# ------------------------------------------------------------------ a cancel that never takes effect
def test_a_run_still_alive_after_the_cancel_grace_is_terminated(db, tmp_path, monkeypatch):
    runs = FakeRuns(tmp_path, monkeypatch)
    mgr = JobManager(db, tmp_path, owner="t")
    sup = Supervisor(mgr)
    job, _ = mgr.submit(request())
    sup.tick()
    folder = runs.started[0]
    runs.write(folder, PLAN, WORKLOAD, CURRENT)
    sup.tick()
    mgr.cancel(job.id)
    sup.tick()
    killed = []

    def fake_terminate(pid, started):
        killed.append(pid)
        runs.die(folder)
        return True
    monkeypatch.setattr(supmod, "terminate_tree", fake_terminate)
    sup.tick()
    assert killed == [] and mgr.get(job.id).state == "cancelling"           # within the grace: wait
    with db.engine.begin() as c:
        c.execute(text("UPDATE jobs SET cancel_requested_at = '2026-11-28T00:00:00+00:00' WHERE id = :i"),
                  {"i": job.id})
    sup.tick()
    j = mgr.get(job.id)
    assert killed and j.state == "cancelled"
    with db.session() as s:
        reason = s.execute(text("SELECT payload FROM job_events WHERE job_id = :i AND type = 'state' "
                                "ORDER BY id DESC LIMIT 1"), {"i": job.id}).scalar()
    assert "terminated" in str(reason)


def test_terminate_never_kills_a_process_with_another_start_time():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert supmod.terminate_tree(proc.pid, "2000-01-01T00:00:00+00:00") is False
        assert proc.poll() is None
    finally:
        proc.kill()
        proc.wait(10)
