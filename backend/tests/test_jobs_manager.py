"""Durable jobs: the state machine, the queue, idempotency, cancel/resume, recovery and adoption.

The run control is replaced by a fake that writes real run folders (run.json, request.json, log.txt) in a
temporary root: bns.app.workspace_runs.state and .cancel run unchanged on them; only starting a process and asking
whether it is alive are faked (workspace_runs.start, workspace_runs._alive and control._alive)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm.exc import StaleDataError
from studio_data import TOKEN

from bns.app import control
from bns.app import workspace_runs as wr
from bns.runtime import PROJECT_ROOT
from bns_studio.database import Database, upgrade
from bns_studio.database.models import Event, Job, JobCheckpoint, JobEvent
from bns_studio.jobs import JobError, JobManager, RequestError, Supervisor
from bns_studio.jobs import requests as rq
from bns_studio.jobs import supervisor as supmod
from bns_studio.main import create_app
from bns_studio.services import run_readiness
from bns_studio.settings import Settings


class FakeRuns:
    """Run folders as workspace_runs.start writes them; the process is a pid in `alive`."""

    def __init__(self, root: Path, monkeypatch):
        self.root, self.alive, self.started, self.n = root, set(), [], 0
        monkeypatch.setattr(wr, "start", self.start)
        monkeypatch.setattr(wr, "_alive", self.is_alive)
        monkeypatch.setattr(control, "_alive", self.is_alive)

    def start(self, root, experiment, carriers, *, target=None):
        self.n += 1
        folder = wr.folder_root(root) / f"20261128T{100000000000 + self.n}Z"
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"experiment": experiment, "carriers": carriers,
                                                     "coverage_target": target}), encoding="utf-8")
        pid = 50_000 + self.n
        (folder / "request.json").write_text(json.dumps({
            "experiment": {"id": experiment.get("experiment_id"), "name": experiment.get("name")},
            "carriers": carriers, "argv": [], "pid": pid, "started_utc": datetime.now(UTC).isoformat()}),
            encoding="utf-8")
        (folder / "log.txt").write_text("", encoding="utf-8")
        self.alive.add(pid)
        self.started.append(folder)
        return folder

    def is_alive(self, pid, started_utc):
        return int(pid) in self.alive

    @staticmethod
    def write(folder: Path, *lines: str) -> None:
        with open(Path(folder) / "log.txt", "a", encoding="utf-8") as f:
            f.write("".join(line + "\n" for line in lines))

    def die(self, folder: Path) -> None:
        self.alive.discard(json.loads((Path(folder) / "request.json").read_text(encoding="utf-8"))["pid"])


def request(name: str = "a", carriers=("lte_1800",)) -> dict:
    exp = {"experiment_id": f"exp-{name}", "name": name.upper(), "area": "area", "variant": "variant",
           "profile": "preview", "stations": [{"station_id": "S1"}], "carriers": [{"id": c} for c in carriers]}
    return {"kind": "workspace_run", "experiment_id": f"exp-{name}", "experiment": exp, "carriers": list(carriers),
            "coverage_target": None}


WORKLOAD = 'WORKLOAD {"jobs": 3, "cached": 0, "to_trace": 3}'
PLAN = 'PLAN {"batch_size": null, "expected_seconds": 8.9, "basis": "scene"}'
CURRENT = 'CURRENT {"scenario": "lte_1800", "station": "S1", "sector": 1, "bearing_deg": 7.0}'
CRASH = 'ATTEMPT {"attempt": 1, "exit_code": 3221226505, "seconds": 1.7, "batch": 1, "jobs": 3}'
COMMIT = 'ATTEMPT {"attempt": 2, "exit_code": 0, "seconds": 26.9, "batch": 1, "jobs": 3}'


def finish(runs: FakeRuns, folder: Path) -> None:
    runs.write(folder, "EVALUATING", f"OUTPUT {folder.parent / 'multi_site-test-run'}",
               'DONE {"trace_seconds": 26.9, "wall_seconds": 30.0}')
    runs.die(folder)


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "bns.sqlite")
    upgrade(d)
    yield d
    d.dispose()


@pytest.fixture
def runs(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    return FakeRuns(root, monkeypatch)


@pytest.fixture
def mgr(db, runs):
    return JobManager(db, runs.root, owner="owner-1")


@pytest.fixture
def sup(mgr):
    return Supervisor(mgr)


def job(db, job_id) -> Job:
    with db.session() as s:
        return s.get(Job, job_id)


def job_events(db, job_id, type_=None) -> list[JobEvent]:
    with db.session() as s:
        q = select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id)
        return list(s.scalars(q.where(JobEvent.type == type_) if type_ else q))


def stream(db, entity_id=None) -> list[Event]:
    with db.session() as s:
        q = select(Event).order_by(Event.seq)
        return list(s.scalars(q.where(Event.entity_id == entity_id) if entity_id else q))


# ------------------------------------------------------------------ state machine

def test_jobs_a_job_runs_through_every_state_with_events_and_checkpoints(db, mgr, sup, runs):
    j, created = mgr.submit(request())
    assert created and j.state == "queued" and len(j.input_hash) == 64
    assert [e.type for e in stream(db, j.id)] == ["job.created"]
    sup.tick()
    row = job(db, j.id)
    assert row.state == "running" and row.legacy_folder.startswith("outputs/app_runs/workspace/")
    assert row.pid == 50_001 and row.owner == "owner-1" and row.started_at and len(runs.started) == 1
    folder = runs.started[0]
    runs.write(folder, 'POWER {"name": "Balanced"}', WORKLOAD, PLAN, CURRENT, "JIT session error: ...", CRASH)
    sup.tick()
    row = job(db, j.id)
    assert (row.progress_done, row.progress_total, row.committed, row.retries) == (0, 3, 0, 1)
    runs.write(folder, "PROGRESS 1/3 8.2 s", "PROGRESS 2/3 8.4 s", "PROGRESS 3/3 8.3 s", COMMIT)
    sup.tick()
    assert job(db, j.id).committed == 3
    finish(runs, folder)
    for _ in range(3):                                       # later ticks change nothing
        sup.tick()
    row = job(db, j.id)
    assert row.state == "completed" and row.output_run_key == "multi_site-test-run" and row.finished_at
    assert (row.progress_done, row.progress_total, row.committed, row.retries) == (3, 3, 3, 1)
    assert row.run_id is None                                 # no importer in this test: recorded, not imported
    # every log line is one job event, numbered by its line, none twice
    lines = [e.payload["line"] for e in job_events(db, j.id) if "line" in e.payload]
    assert lines == list(range(13))
    assert [e.payload["data"]["exit_code"] for e in job_events(db, j.id, "attempt")] == [3221226505, 0]
    states = [(e.payload["from"], e.payload["to"]) for e in job_events(db, j.id, "state")]
    assert states == [(None, "queued"), ("queued", "running"), ("running", "completed")]
    with db.session() as s:
        ckpts = list(s.scalars(select(JobCheckpoint).where(JobCheckpoint.job_id == j.id).order_by(JobCheckpoint.id)))
    assert [(c.traces_committed, c.cached, c.to_trace) for c in ckpts] == [(0, 0, 3), (3, 0, 3)]
    types = [e.type for e in stream(db, j.id)]
    assert types[0] == "job.created" and types[-1] == "job.state" and types.count("job.attempt") == 2
    assert types.count("job.checkpoint") == 2 and "job.started" in types
    final = stream(db, j.id)[-1]
    assert final.payload["to"] == "completed" and final.payload["committed"] == 3 and final.revision == row.revision
    described = mgr.describe([row])[0]
    assert described["execution"] == "Completed" and described["output_run"] == "multi_site-test-run"
    assert [a["exit_code"] for a in described["attempts"]] == [3221226505, 0]
    assert described["log_tail"][-1].startswith("DONE") and len(described["checkpoints"]) == 2


def test_jobs_run_one_at_a_time_oldest_first(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    b, _ = mgr.submit(request("b"))
    c, _ = mgr.submit(request("c"))
    sup.tick()
    sup.tick()
    assert [job(db, x.id).state for x in (a, b, c)] == ["running", "queued", "queued"] and len(runs.started) == 1
    runs.write(runs.started[0], WORKLOAD)
    finish(runs, runs.started[0])
    sup.tick()                                               # a completes, then b starts in the same tick
    assert [job(db, x.id).state for x in (a, b, c)] == ["completed", "running", "queued"] and len(runs.started) == 2
    assert json.loads((runs.started[1] / "run.json").read_text(encoding="utf-8"))["experiment"]["name"] == "B"


def test_jobs_wait_while_a_run_outside_the_table_is_alive(db, mgr, sup, runs, monkeypatch):
    monkeypatch.setattr(supmod, "ADOPT_SECONDS", 1e9)       # adopted only at the first tick
    sup.tick()
    external = runs.start(runs.root, request("x")["experiment"], ["lte_1800"])   # started by the Streamlit page
    a, _ = mgr.submit(request("a"))
    sup.tick()
    assert job(db, a.id).state == "queued" and len(runs.started) == 1
    runs.die(external)
    sup.tick()
    assert job(db, a.id).state == "running"


# ------------------------------------------------------------------ submission

def test_jobs_the_same_idempotency_key_returns_the_same_job(mgr):
    a, created = mgr.submit(request("a"), "key-1")
    again, created_again = mgr.submit(request("a"), "key-1")
    assert created and not created_again and again.id == a.id
    with pytest.raises(JobError) as e:
        mgr.submit(request("b"), "key-1")
    assert e.value.status == 409 and e.value.code == "idempotency_conflict"


def test_jobs_a_duplicate_input_returns_the_queued_or_running_job(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    dup, created = mgr.submit(request("a"))
    assert dup.id == a.id and not created
    sup.tick()
    dup, created = mgr.submit(request("a"))
    assert dup.id == a.id and not created                     # still the running one
    other, created = mgr.submit(request("a", carriers=("lte_1800", "nr_3500")))
    assert created and other.id != a.id                       # a different input is a new job
    finish(runs, runs.started[0])
    sup.tick()
    again, created = mgr.submit(request("a"))
    assert created and again.id != a.id                       # the first one finished: a new run


def test_jobs_the_input_hash_is_canonical():
    a = request("a")
    b = json.loads(json.dumps(a))
    b["experiment"] = dict(reversed(list(b["experiment"].items())))
    b["experiment_id"] = None                                # the source of the configuration is not hashed
    assert rq.input_hash(a) == rq.input_hash(b)
    b["coverage_target"] = 0.9
    assert rq.input_hash(a) != rq.input_hash(b)


# ------------------------------------------------------------------ cancel and resume

def test_jobs_cancel_a_queued_job_at_once(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    assert mgr.cancel(a.id).state == "cancelled"
    assert mgr.cancel(a.id).state == "cancelled"              # idempotent
    sup.tick()
    assert runs.started == [] and job(db, a.id).finished_at
    assert [e.payload["to"] for e in job_events(db, a.id, "state")] == ["queued", "cancelled"]


def test_jobs_cancel_a_running_job_through_its_cancel_file(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    sup.tick()
    folder = runs.started[0]
    runs.write(folder, WORKLOAD, "PROGRESS 1/3 8.2 s")
    sup.tick()
    first = mgr.cancel(a.id)
    assert first.state == "cancelling" and (folder / "cancel").exists() and first.cancel_requested_at
    second = mgr.cancel(a.id)
    assert second.state == "cancelling" and second.revision == first.revision     # idempotent: no change
    (folder / "cancel").unlink()                             # as if the server crashed before writing it
    sup.tick()
    assert (folder / "cancel").exists()                       # the supervisor writes it again
    runs.write(folder, "CANCELLED committed traces stay cached; run again to resume.")
    runs.die(folder)
    sup.tick()
    row = job(db, a.id)
    assert row.state == "cancelled" and row.error is None
    assert [e.payload["to"] for e in job_events(db, a.id, "state")] == ["queued", "running", "cancelling",
                                                                         "cancelled"]
    assert mgr.cancel(a.id).state == "cancelled"


def test_jobs_a_cancel_during_evaluation_completes(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    sup.tick()
    runs.write(runs.started[0], WORKLOAD, COMMIT, "EVALUATING")
    sup.tick()
    mgr.cancel(a.id)
    finish(runs, runs.started[0])
    sup.tick()
    row = job(db, a.id)
    assert row.state == "completed"
    assert "not interruptible" in job_events(db, a.id, "state")[-1].payload["reason"]


def test_jobs_resume_queues_the_same_request(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    sup.tick()
    runs.write(runs.started[0], WORKLOAD, "ERROR a worker never exited cleanly")
    runs.die(runs.started[0])
    sup.tick()
    assert job(db, a.id).state == "failed" and job(db, a.id).error == "a worker never exited cleanly"
    b, created = mgr.resume(a.id)
    assert created and b.state == "queued" and b.resumed_from == a.id and b.input_hash == a.input_hash
    assert b.request == job(db, a.id).request
    again, created = mgr.resume(a.id)
    assert again.id == b.id and not created                   # the queued resumption, not a second one
    assert mgr.describe([job(db, a.id)])[0]["resumed_by"] == b.id
    sup.tick()
    runs.write(runs.started[1], 'WORKLOAD {"jobs": 3, "cached": 3, "to_trace": 0}')
    sup.tick()
    with db.session() as s:
        ckpt = s.scalars(select(JobCheckpoint).where(JobCheckpoint.job_id == b.id)).one()
    assert (ckpt.cached, ckpt.to_trace) == (3, 0)             # the run skipped what the first one committed
    finish(runs, runs.started[1])
    sup.tick()
    with pytest.raises(JobError) as e:
        mgr.resume(b.id)
    assert e.value.status == 409 and e.value.code == "not_resumable"


# ------------------------------------------------------------------ process ends and recovery

def test_jobs_a_process_that_ends_without_a_final_line_failed(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    sup.tick()
    runs.write(runs.started[0], WORKLOAD, "PROGRESS 1/3 8.2 s")
    runs.die(runs.started[0])
    sup.tick()
    row = job(db, a.id)
    assert row.state == "failed" and "without a final log line" in row.error


def test_jobs_recovery_after_a_restart(db, mgr, sup, runs):
    """running + dead pid → interrupted (no final line), completed (DONE/OUTPUT) or cancelled (CANCELLED)."""
    outcomes = {}
    for name, end in (("lost", None), ("done", "done"), ("stopped", "cancelled")):
        j, _ = mgr.submit(request(name))
        sup.tick()
        folder = runs.started[-1]
        runs.write(folder, WORKLOAD, CURRENT)
        sup.tick()
        # the server stops here; the run ends while nobody watches
        if end == "done":
            finish(runs, folder)
        else:
            if end == "cancelled":
                runs.write(folder, "CANCELLED committed traces stay cached; run again to resume.")
            runs.die(folder)
        restarted = Supervisor(JobManager(db, runs.root, owner=f"owner-{name}"))
        restarted.tick()
        outcomes[name] = job(db, j.id)
        sup = restarted
    assert outcomes["lost"].state == "interrupted" and "server was stopped" in outcomes["lost"].error
    assert outcomes["done"].state == "completed" and outcomes["done"].output_run_key == "multi_site-test-run"
    assert outcomes["stopped"].state == "cancelled"
    resumed, created = JobManager(db, runs.root, owner="x").resume(outcomes["lost"].id)
    assert created and resumed.resumed_from == outcomes["lost"].id


def test_jobs_a_live_run_is_reattached_without_duplicate_events(db, mgr, sup, runs):
    a, _ = mgr.submit(request("a"))
    sup.tick()
    folder = runs.started[0]
    runs.write(folder, WORKLOAD, PLAN)
    sup.tick()
    runs.write(folder, CURRENT, "PROGRESS 1/3 8.2 s")         # written while the server is stopped
    with open(folder / "log.txt", "a", encoding="utf-8") as f:
        f.write("PROGRESS 2/3")                               # a line still being written
    restarted = Supervisor(JobManager(db, runs.root, owner="owner-2"))
    restarted.tick()
    row = job(db, a.id)
    # workspace_runs.state already counts the partial PROGRESS line; the job events wait for its newline
    assert row.state == "running" and row.owner == "owner-2" and row.progress_done == 2
    assert [e.payload["line"] for e in job_events(db, a.id) if "line" in e.payload] == [0, 1, 2, 3]
    assert job_events(db, a.id, "reattached")[0].payload["previous_owner"] == "owner-1"
    with open(folder / "log.txt", "a", encoding="utf-8") as f:
        f.write(" 8.4 s\n")
    finish(runs, folder)
    restarted.tick()
    lines = [e.payload for e in job_events(db, a.id) if "line" in e.payload]
    assert [p["line"] for p in lines] == list(range(8)) and lines[4]["text"] == "PROGRESS 2/3 8.4 s"
    assert job(db, a.id).state == "completed"


def test_jobs_legacy_run_folders_are_adopted_once(db, mgr, sup, runs, monkeypatch):
    done = runs.start(runs.root, request("old")["experiment"], ["lte_1800"])
    runs.write(done, WORKLOAD, COMMIT)
    finish(runs, done)
    live = runs.start(runs.root, request("live")["experiment"], ["lte_1800"])
    runs.write(live, WORKLOAD, CURRENT)
    sup.tick()
    with db.session() as s:
        adopted = {j.legacy_folder.rsplit("/", 1)[-1]: j for j in s.scalars(select(Job))}
    assert set(adopted) == {done.name, live.name}
    old, current = adopted[done.name], adopted[live.name]
    assert old.state == "completed" and old.output_run_key == "multi_site-test-run" and old.committed == 3
    assert old.request["experiment"]["name"] == "OLD" and rq.complete(old.request)
    assert current.state == "running" and current.owner == "owner-1"
    assert len([e for e in job_events(db, old.id) if "line" in e.payload]) == 5
    monkeypatch.setattr(supmod, "ADOPT_SECONDS", 0.0)
    sup.tick()
    sup.tick()
    with db.session() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 2                  # idempotent
    a, _ = mgr.submit(request("a"))
    sup.tick()
    assert job(db, a.id).state == "queued"                    # the adopted live run holds the CPU
    finish(runs, live)
    sup.tick()
    assert job(db, current.id).state == "completed" and job(db, a.id).state == "running"


def test_jobs_a_second_supervisor_on_the_same_database_stays_passive(db, mgr, sup, runs):
    runs.alive.add(os.getpid())                              # the first server's process is alive
    other = Supervisor(JobManager(db, runs.root, owner="owner-2"))
    sup.tick()
    a, _ = mgr.submit(request("a"))
    other.tick()
    assert sup.is_owner and not other.is_owner and job(db, a.id).state == "queued" and runs.started == []
    sup.stop()                                               # releases the lease
    other.tick()
    assert other.is_owner and job(db, a.id).state == "running" and job(db, a.id).owner == "owner-2"


# ------------------------------------------------------------------ events

def test_jobs_events_exist_only_for_committed_changes(db, mgr):
    a, _ = mgr.submit(request("a"))
    before = len(stream(db))
    with pytest.raises(RuntimeError):
        with db.session() as s:
            row = s.get(Job, a.id)
            mgr.transition(s, row, "running")
            raise RuntimeError("rolled back")
    assert len(stream(db)) == before and job(db, a.id).state == "queued"
    with db.session() as s1, db.session() as s2:              # two writers on the same revision
        r1, r2 = s1.get(Job, a.id), s2.get(Job, a.id)
        mgr.transition(s1, r1, "running")
        s1.commit()
        with pytest.raises(StaleDataError):
            mgr.transition(s2, r2, "cancelled")
        s2.rollback()
    assert [e.payload.get("to") for e in stream(db, a.id)] == ["queued", "running"]
    with pytest.raises(JobError) as e:
        with db.session() as s:
            mgr.transition(s, s.get(Job, a.id), "queued")
    assert e.value.code == "invalid_transition"


def test_jobs_progress_events_are_throttled(db, mgr, sup, runs, monkeypatch):
    monkeypatch.setattr(supmod, "PROGRESS_EVENT_SECONDS", 3600.0)
    a, _ = mgr.submit(request("a"))
    sup.tick()
    for n in range(1, 4):
        runs.write(runs.started[0], f"PROGRESS {n}/3 8.0 s")
        sup.tick()
    types = [e.type for e in stream(db, a.id)]
    assert types.count("job.progress") == 1                   # the first one; the next ones wait
    assert job(db, a.id).progress_done == 3                   # the row is current regardless
    assert len(job_events(db, a.id, "progress")) == 3


# ------------------------------------------------------------------ API

@pytest.fixture
def api(tmp_path, runs, monkeypatch):
    stored = {}

    def resolve(root, *, experiment_id, experiment, carriers, coverage_target, kind="workspace_run"):
        if experiment_id == "missing":
            raise RequestError(404, "not_found", "No experiment 'missing'")
        r = request(experiment_id or "inline", tuple(carriers))
        stored[r["experiment_id"]] = r
        return r

    monkeypatch.setattr(rq, "resolve", resolve)
    # the resolved experiments above are stand-ins without a scene: the resource check of a real design is
    # tested in test_run_resources.py
    monkeypatch.setattr(run_readiness, "require_resources", lambda root, stored: {})
    settings = Settings(root=runs.root, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist",
                        session_token=TOKEN)
    app = create_app(settings)
    app.state.jobs_autostart = False                         # the test ticks the supervisor itself
    with TestClient(app, base_url=f"http://127.0.0.1:{settings.port}", headers={"x-csrf-token": TOKEN}) as c:
        c.supervisor = app.state.job_supervisor
        yield c


def test_jobs_api_submit_list_cancel_resume_and_events(api, runs):
    body = {"experiment_id": "a", "carriers": ["lte_1800"]}
    r = api.post("/api/v1/jobs", json=body, headers={"Idempotency-Key": "k-1"})
    assert r.status_code == 202
    first = r.json()
    assert first["state"] == "queued" and first["execution"] == "Queued" and first["experiment"]["id"] == "exp-a"
    again = api.post("/api/v1/jobs", json=body, headers={"Idempotency-Key": "k-1"}).json()
    assert again["job_id"] == first["job_id"]
    conflict = api.post("/api/v1/jobs", json={"experiment_id": "b", "carriers": ["lte_1800"]},
                        headers={"Idempotency-Key": "k-1"})
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "idempotency_conflict"
    assert api.post("/api/v1/jobs", json={"experiment_id": "missing", "carriers": ["x"]}).status_code == 404
    api.supervisor.tick()
    running = api.get(f"/api/v1/jobs/{first['job_id']}").json()
    assert running["state"] == "running" and running["legacy_folder"] and running["heartbeat_at"]
    runs.write(runs.started[0], WORKLOAD, CURRENT)
    api.supervisor.tick()
    live = api.get(f"/api/v1/jobs/{first['job_id']}").json()
    assert live["current"]["sector"] == 1 and live["checkpoints"][0]["to_trace"] == 3
    legacy = api.get(f"/api/v1/jobs/{runs.started[0].name}").json()
    assert legacy["job_id"] == first["job_id"]               # the legacy run id still finds the job
    cancelled = api.post(f"/api/v1/jobs/{first['job_id']}/cancel").json()
    assert cancelled["state"] == "cancelling"
    runs.write(runs.started[0], "CANCELLED stopped")
    runs.die(runs.started[0])
    api.supervisor.tick()
    assert api.get("/api/v1/jobs", params={"state": "cancelled"}).json()[0]["job_id"] == first["job_id"]
    resumed = api.post(f"/api/v1/jobs/{first['job_id']}/resume")
    assert resumed.status_code == 202 and resumed.json()["resumed_from"] == first["job_id"]
    listed = api.get("/api/v1/jobs").json()
    assert [j["job_id"] for j in listed] == [resumed.json()["job_id"], first["job_id"]]       # newest first
    page = api.get(f"/api/v1/jobs/{first['job_id']}/events", params={"limit": 3}).json()
    assert len(page["items"]) == 3 and page["has_more"]
    rest = api.get(f"/api/v1/jobs/{first['job_id']}/events", params={"after": page["next_after"]}).json()
    types = [e["type"] for e in page["items"] + rest["items"]]
    assert types[0] == "state" and "started" in types and types[-1] == "state"
    assert api.get("/api/v1/jobs/not-a-job").status_code == 404
    assert api.get("/api/v1/jobs/01a21ff5-68b4-7710-84d9-37d7927d8792").status_code == 404
    assert api.get("/api/v1/jobs", params={"limit": 0}).status_code == 422


def test_jobs_api_refuses_unsafe_requests_without_the_token(api):
    r = api.post("/api/v1/jobs", json={"experiment_id": "a", "carriers": ["lte_1800"]},
                 headers={"x-csrf-token": "wrong"})
    assert r.status_code == 403


def test_jobs_requests_are_validated_as_before():
    with pytest.raises(RequestError) as e:
        rq.resolve(PROJECT_ROOT, experiment_id=None, experiment=None, carriers=["x"], coverage_target=None)
    assert e.value.code == "invalid_request"
    with pytest.raises(RequestError) as e:
        rq.resolve(PROJECT_ROOT, experiment_id="no-such-experiment", experiment=None, carriers=["x"],
                   coverage_target=None)
    assert e.value.status == 404
    with pytest.raises(RequestError) as e:
        rq.resolve(PROJECT_ROOT, experiment_id=None, experiment={"name": "x"}, carriers=["x"], coverage_target=None)
    assert e.value.code == "invalid_experiment"
    from studio_data import EXPERIMENT
    if not (PROJECT_ROOT / "outputs" / "experiments" / f"{EXPERIMENT}.json").exists():
        pytest.skip("the demonstration experiment is not on this computer")
    with pytest.raises(RequestError) as e:
        rq.resolve(PROJECT_ROOT, experiment_id=EXPERIMENT, experiment=None, carriers=["nope"], coverage_target=None)
    assert e.value.code == "unknown_carrier"
    stored = rq.resolve(PROJECT_ROOT, experiment_id=EXPERIMENT, experiment=None, carriers=["lte_1800"],
                        coverage_target=None)
    assert stored["experiment"]["experiment_id"] == EXPERIMENT and rq.complete(stored)
    inline = dict(stored["experiment"], area="../../etc")
    with pytest.raises(RequestError) as e:
        rq.resolve(PROJECT_ROOT, experiment_id=None, experiment=inline, carriers=["lte_1800"], coverage_target=None)
    assert "area" in e.value.details["fields"]


def test_jobs_the_first_adoption_and_progress_event_do_not_wait_for_the_uptime(db, mgr, sup, runs, monkeypatch):
    """time.monotonic() starts near zero at boot: the first adoption and the first progress event happen at once
    however short the uptime (a 0.0 default held them back for ADOPT_SECONDS / PROGRESS_EVENT_SECONDS)."""
    monkeypatch.setattr(supmod.time, "monotonic", lambda: 5.0)            # five seconds after a reboot
    monkeypatch.setattr(supmod, "PROGRESS_EVENT_SECONDS", 3600.0)
    adopted = []
    monkeypatch.setattr(sup, "adopt", lambda: adopted.append(1) or [])
    a, _ = mgr.submit(request("a"))
    sup.tick()
    assert adopted == [1]
    runs.write(runs.started[0], "PROGRESS 1/3 8.0 s")
    sup.tick()
    assert [e.type for e in stream(db, a.id)].count("job.progress") == 1


def test_jobs_a_scheduled_job_waits_for_its_time(db, mgr, sup, runs, monkeypatch):
    """A17: a job with not_before starts only once that time has come; an unscheduled job queued later may run
    first (it does not wait behind a scheduled one)."""
    clock = {"now": "2026-11-28T20:00:00.000+00:00"}
    monkeypatch.setattr(supmod, "now_utc", lambda: clock["now"])
    later, _ = mgr.submit(request("night"), not_before="2026-11-29T01:00:00+03:00")      # 22:00 UTC
    assert job(db, later.id).not_before == "2026-11-28T22:00:00.000+00:00"            # stored in UTC
    sup.tick()
    assert job(db, later.id).state == "queued" and runs.started == []
    now_job, _ = mgr.submit(request("now"))
    sup.tick()
    assert job(db, now_job.id).state == "running" and job(db, later.id).state == "queued"
    runs.write(runs.started[0], "DONE {}")
    runs.die(runs.started[0])
    sup.tick()
    clock["now"] = "2026-11-28T22:00:00.001+00:00"
    sup.tick()
    assert job(db, later.id).state == "running"


def test_jobs_a_schedule_is_validated(mgr):
    with pytest.raises(JobError) as e:
        mgr.submit(request("bad"), not_before="tomorrow")
    assert e.value.status == 422
    with pytest.raises(JobError) as e:
        mgr.submit(request("naive"), not_before="2026-11-29T01:00:00")                  # no time zone
    assert e.value.status == 422
    with pytest.raises(JobError) as e:
        far = (datetime.now(UTC) + timedelta(days=8)).isoformat()
        mgr.submit(request("far"), not_before=far)                                       # more than 7 days ahead
    assert e.value.status == 422


def test_jobs_api_schedules_a_job_and_refuses_a_bad_time(api, runs):
    later = (datetime.now(UTC) + timedelta(hours=6)).isoformat()
    r = api.post("/api/v1/jobs", json={"experiment_id": "a", "carriers": ["lte_1800"], "not_before": later})
    assert r.status_code == 202 and r.json()["not_before"].endswith("+00:00") and r.json()["state"] == "queued"
    api.supervisor.tick()
    assert api.get(f"/api/v1/jobs/{r.json()['job_id']}").json()["state"] == "queued"
    bad = api.post("/api/v1/jobs", json={"experiment_id": "b", "carriers": ["lte_1800"], "not_before": "soon"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_schedule"


# ------------------------------------------------------------------ A17: scheduled jobs (Phase 4 review and closure)
def _in(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def test_jobs_a_duplicate_is_returned_only_with_the_same_schedule(mgr):
    """'Run now' must never hand back an identical job that waits for tomorrow, and scheduling over an identical
    queued job must not silently drop the schedule: either the same schedule (the same job) or 409."""
    later, _ = mgr.submit(request("a"), not_before=_in(6))
    again, created = mgr.submit(request("a"), not_before=later.not_before)
    assert again.id == later.id and not created
    with pytest.raises(JobError) as now:
        mgr.submit(request("a"))
    assert now.value.status == 409 and now.value.code == "duplicate_scheduled"
    assert now.value.details["job_id"] == later.id and now.value.details["not_before"] == later.not_before
    queued, _ = mgr.submit(request("b"))
    with pytest.raises(JobError) as sched:
        mgr.submit(request("b"), not_before=_in(2))
    assert sched.value.status == 409 and sched.value.details == {"job_id": queued.id, "not_before": None}


def test_jobs_a_scheduled_job_survives_a_server_restart(db, mgr, runs, monkeypatch):
    clock = {"now": "2026-11-28T20:00:00.000+00:00"}
    monkeypatch.setattr(supmod, "now_utc", lambda: clock["now"])
    job_, _ = mgr.submit(request("night"), not_before="2026-11-28T22:00:00+00:00")
    first = Supervisor(JobManager(db, runs.root, owner="server-1"))
    first.tick()
    first.stop()                                           # the server stops before the time
    second = Supervisor(JobManager(db, runs.root, owner="server-2"))
    second.tick()                                          # restarted, still early: stays queued
    assert job(db, job_.id).state == "queued" and job(db, job_.id).not_before == "2026-11-28T22:00:00.000+00:00"
    clock["now"] = "2026-11-28T23:30:00.000+00:00"         # the server was down at 22:00: it starts now
    second.tick()
    assert job(db, job_.id).state == "running" and len(runs.started) == 1


def test_jobs_a_due_scheduled_job_starts_once_with_two_servers(db, runs, monkeypatch):
    monkeypatch.setattr(supmod, "now_utc", lambda: "2026-11-28T23:00:00.000+00:00")
    m1, m2 = JobManager(db, runs.root, owner="a"), JobManager(db, runs.root, owner="b")
    job_, _ = m1.submit(request("x"), not_before="2026-11-28T22:00:00+00:00")
    s1, s2 = Supervisor(m1), Supervisor(m2)
    s1.tick()
    s2.tick()
    s1.tick()
    assert len(runs.started) == 1 and job(db, job_.id).state == "running"


def test_jobs_a_cancelled_scheduled_job_never_starts(db, mgr, sup, runs, monkeypatch):
    clock = {"now": "2026-11-28T20:00:00.000+00:00"}
    monkeypatch.setattr(supmod, "now_utc", lambda: clock["now"])
    job_, _ = mgr.submit(request("night"), not_before="2026-11-28T22:00:00+00:00")
    mgr.cancel(job_.id)
    clock["now"] = "2026-11-28T23:00:00.000+00:00"
    sup.tick()
    assert job(db, job_.id).state == "cancelled" and runs.started == []


@pytest.mark.parametrize("value, stored", [
    ("2026-11-29T01:00:00+03:00", "2026-11-28T22:00:00.000+00:00"),       # Baghdad (UTC+3, no daylight saving)
    ("2026-11-28T22:00:00Z", "2026-11-28T22:00:00.000+00:00"),
    ("2026-11-28T17:00:00-05:00", "2026-11-28T22:00:00.000+00:00"),
    ("2026-11-28T22:00:00.123456+00:00", "2026-11-28T22:00:00.123+00:00"),
])
def test_jobs_schedule_times_in_any_zone_are_stored_in_utc(mgr, value, stored):
    from bns_studio.jobs.manager import schedule_time
    assert schedule_time(value) == stored


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+03:00",   # below year 1 in UTC: OverflowError before
                                   "9999-12-31T23:59:59+00:00", "2026-13-01T00:00:00Z", "2026-11-28T22:00:00",
                                   "x" * 40])
def test_jobs_impossible_schedule_times_are_422_not_500(mgr, value):
    from bns_studio.jobs.manager import schedule_time
    with pytest.raises(JobError) as e:
        schedule_time(value)
    assert e.value.status == 422
