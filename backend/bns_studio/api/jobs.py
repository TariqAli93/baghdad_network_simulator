"""Simulation jobs (Phase 2): a durable job table over the existing run control.

A job is a run of scripts/run_workspace.py started by bns.app.workspace_runs, in its own process group: it
survives a closed or refreshed browser and a restarted server, traces through the isolated workers with their
retries, and commits traces to the path-gain cache as workers exit cleanly. The job table (bns_studio.jobs) queues
jobs, starts one at a time, follows the run's log, records every state change with a job event and a stream event
(GET /api/v1/events), and recovers after a restart (a live run is re-attached; a dead one is settled from its log or
marked interrupted). Runs started by the Streamlit page appear here as adopted jobs.
"""

from __future__ import annotations

import re
from typing import Any, Literal, get_args

from fastapi import APIRouter, FastAPI, Header, Query, Request
from pydantic import BaseModel, Field

from bns_studio.errors import ApiError
from bns_studio.jobs import JobError, JobManager, RequestError, Supervisor, instance_id
from bns_studio.jobs import requests as rq
from bns_studio.jobs.states import STATES
from bns_studio.services import run_readiness

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])
JOB_REF = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}|\d{8}T\d{12}Z")
JobState = Literal["queued", "running", "cancelling", "completed", "failed", "cancelled", "interrupted"]
assert set(get_args(JobState)) == set(STATES)


class JobRequest(BaseModel):
    kind: str = Field("workspace_run", pattern="^workspace_run$")
    trace_only: bool = Field(False, description="Compute missing path gains; do not publish a scientific result")
    project_id: str | None = Field(None, max_length=36)
    area_revision: str | None = Field(None, max_length=64)
    scene_version: str | None = Field(None, max_length=128)
    experiment_id: str | None = Field(None, description="a saved experiment (outputs/experiments)")
    experiment: dict | None = Field(None, description="an unsaved configuration, as bns.app.experiments writes it")
    carriers: list[str] = Field(..., min_length=1)
    coverage_target: float | None = Field(None, gt=0, le=1)
    not_before: str | None = Field(None, max_length=40, description=(
        "A17: do not start before this ISO time with a zone (at most 7 days ahead). The computer must stay awake and "
        "the studio server running until then: a browser cannot keep a computer awake or restart a stopped server."))


class JobCheckpoint(BaseModel):
    ts: str
    traces_committed: int = Field(description="traces this run committed to the path-gain cache so far")
    cached: int = Field(description="traces of the run that were already cached when it started (WORKLOAD)")
    to_trace: int = Field(description="traces the run had to compute when it started (WORKLOAD)")


class Job(BaseModel):
    job_id: str = Field(description="UUIDv7")
    kind: str
    state: JobState
    execution: str = Field(description="the state's display name: Queued, Running, Cancelling, Completed, Failed, "
                                       "Cancelled, Interrupted")
    experiment: dict = Field(description="{id, name} of the experiment")
    carriers: list[str]
    coverage_target: float | None = None
    done: int
    total: int
    committed: int
    retries: int
    evaluating: bool
    current: dict | None
    attempts: list[dict] = Field(description="worker attempts: batch, jobs, attempt, exit_code (0 = committed), "
                                             "seconds")
    elapsed_seconds: float | None
    remaining_seconds: float | None
    output_run: str | None = Field(description="the run folder written by a completed job")
    run_id: str | None = Field(description="the imported run (studio database), when imported")
    error: str | None
    log_tail: list[str]
    input_hash: str = Field(description="SHA-256 of the canonical JSON of the effective input")
    resumed_from: str | None
    resumed_by: str | None = Field(description="the job that resumed this one, if any")
    resumable: bool
    legacy_folder: str | None = Field(description="the run's state folder (outputs/app_runs/workspace/<id>)")
    pid: int | None
    owner: str | None = Field(description="the server instance supervising the job")
    created_at: str
    not_before: str | None = Field(None, description="a scheduled job is not started before this time (UTC)")
    started_at: str | None
    finished_at: str | None
    heartbeat_at: str | None
    cancel_requested_at: str | None
    revision: int
    checkpoints: list[JobCheckpoint]


class JobEventItem(BaseModel):
    id: int
    ts: str
    type: str = Field(description="state, started, log, progress, attempt, error, note, adopted, reattached, "
                                  "run_linked")
    payload: dict[str, Any]


class JobEventPage(BaseModel):
    items: list[JobEventItem]
    next_after: int = Field(description="pass as `after` for the next page")
    has_more: bool


def install(app: FastAPI) -> None:
    """The job manager on app.state.jobs; its supervisor starts with the application and stops with it (the run
    processes continue)."""
    manager = JobManager(app.state.db, app.state.settings.root, owner=instance_id())
    supervisor = Supervisor(manager)
    app.state.jobs, app.state.job_supervisor = manager, supervisor

    def start(app: FastAPI) -> None:
        if getattr(app.state, "jobs_autostart", True):
            supervisor.start()

    app.state.on_start.append(start)
    app.state.on_stop.append(lambda app: supervisor.stop())


def _manager(request: Request) -> JobManager:
    return request.app.state.jobs


def _api_error(exc: JobError | RequestError) -> ApiError:
    return ApiError(exc.status, exc.code, exc.message, exc.details)


def _ref(job_id: str) -> str:
    if not JOB_REF.fullmatch(job_id):
        raise ApiError(404, "not_found", f"No job {job_id!r}")
    return job_id


def _one(m: JobManager, job) -> Job:
    return Job(**m.describe([job])[0])


@router.post("", status_code=202, response_model=Job)
def create_job(body: JobRequest, request: Request,
               idempotency_key: str | None = Header(None, alias="Idempotency-Key", max_length=128,
                                                    pattern=r"^[\x21-\x7e]+$")) -> Job:
    """Queue a simulation (202). The same Idempotency-Key returns the job it created (a different body under that
    key is refused, 409); a queued or running job with the same input is returned instead of a duplicate. Jobs run
    one at a time, oldest first."""
    m = _manager(request)
    try:
        stored = rq.resolve(request.app.state.settings.root, experiment_id=body.experiment_id,
                            experiment=body.experiment, carriers=body.carriers,
                            coverage_target=body.coverage_target, kind=body.kind)
        if body.trace_only:
            if not body.project_id or body.experiment is None:
                raise ApiError(422, "invalid_request", "Trace-only jobs require a project and an inline candidate plan")
            stored["trace_only"] = True
        stored = run_readiness.prepare(m.root, m.db, stored, body.project_id, body.area_revision, body.scene_version)
        job, _ = m.submit(stored, idempotency_key, not_before=body.not_before)
    except (JobError, RequestError) as exc:
        raise _api_error(exc) from exc
    return _one(m, job)


@router.get("", response_model=list[Job])
def list_jobs(request: Request, limit: int = Query(20, ge=1, le=200), state: JobState | None = None) -> list[Job]:
    """Newest first."""
    m = _manager(request)
    return [Job(**d) for d in m.describe(m.list(limit, state))]


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: str, request: Request) -> Job:
    """A job by its id (or by the legacy run id, the state folder's name)."""
    m = _manager(request)
    try:
        return _one(m, m.get(_ref(job_id)))
    except JobError as exc:
        raise _api_error(exc) from exc


@router.post("/{job_id}/cancel", response_model=Job)
def cancel_job(job_id: str, request: Request) -> Job:
    """Idempotent. A queued job is cancelled at once. A running job becomes `cancelling` and the run's cancel file
    is written: the worker in progress is stopped (its traces are discarded) and the run ends as `cancelled`; every
    trace committed before stays in the path-gain cache, so a resumed job skips it. The cancel file is honoured
    only while a worker traces: evaluation (after the last trace) is not interruptible, and a job cancelled then
    completes."""
    m = _manager(request)
    try:
        return _one(m, m.cancel(_ref(job_id)))
    except JobError as exc:
        raise _api_error(exc) from exc


@router.post("/{job_id}/resume", status_code=202, response_model=Job)
def resume_job(job_id: str, request: Request,
               idempotency_key: str | None = Header(None, alias="Idempotency-Key", max_length=128,
                                                    pattern=r"^[\x21-\x7e]+$")) -> Job:
    """A new queued job with the same request as a failed, cancelled or interrupted one (`resumed_from`). The run
    traces only what is not cached yet: its first checkpoint reports `cached` and `to_trace`. A schedule is not
    carried over: a resumed job runs as soon as nothing else runs (schedule a new job for a later start)."""
    m = _manager(request)
    try:
        job, _ = m.resume(_ref(job_id), idempotency_key)
    except JobError as exc:
        raise _api_error(exc) from exc
    return _one(m, job)


@router.get("/{job_id}/events", response_model=JobEventPage)
def list_job_events(job_id: str, request: Request, after: int = Query(0, ge=0),
                    limit: int = Query(200, ge=1, le=1000)) -> JobEventPage:
    """The job's own record, oldest first: state changes, every log line of the run (attempts with exit codes,
    progress, errors) and notes."""
    m = _manager(request)
    try:
        rows, more = m.job_events(_ref(job_id), after, limit)
    except JobError as exc:
        raise _api_error(exc) from exc
    items = [JobEventItem(id=e.id, ts=e.ts, type=e.type, payload=e.payload or {}) for e in rows]
    return JobEventPage(items=items, next_after=items[-1].id if items else after, has_more=more)
