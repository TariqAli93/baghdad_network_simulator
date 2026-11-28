"""Simulation jobs (Phase 0: the existing workspace run control behind REST).

A job is a run of scripts/run_workspace.py started by bns.app.workspace_runs, in its own process
group: it survives a closed or refreshed browser and a restarted server, traces through the isolated
workers with their retries, and commits traces to the path-gain cache as workers exit cleanly. Its
state is read back from the run's own log (workspace_runs.state), so the server keeps no state a
restart could lose. Phase 2 adds the SQLite job table, events and recovery on top of the same calls.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from bns.app import experiments as xp
from bns.app import workspace_runs as wr
from bns_studio.errors import ApiError

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])
JOB_ID = re.compile(r"\d{8}T\d{12}Z")
# the legacy UI enforced "one run at a time" by hiding its buttons; here the check and the start are one
# step (workspace_runs.start writes request.json after the process starts, so two requests could both pass)
_START = threading.Lock()


class JobRequest(BaseModel):
    kind: str = Field("workspace_run", pattern="^workspace_run$")
    experiment_id: str | None = Field(None, description="a saved experiment (outputs/experiments)")
    experiment: dict | None = Field(None, description="an unsaved configuration, as bns.app.experiments writes it")
    carriers: list[str] = Field(..., min_length=1)
    coverage_target: float | None = Field(None, gt=0, le=1)


class Job(BaseModel):
    job_id: str
    execution: str                  # Running | Completed | Cancelled | Failed (the legacy run states)
    experiment: dict
    carriers: list[str]
    done: int
    total: int
    committed: int
    retries: int
    evaluating: bool
    current: dict | None
    attempts: list[dict]
    elapsed_seconds: float
    remaining_seconds: float | None
    output_run: str | None
    error: str | None
    log_tail: list[str]


def _folder(request: Request, job_id: str) -> Path:
    if not JOB_ID.fullmatch(job_id):
        raise ApiError(404, "not_found", f"No job {job_id!r}")
    folder = wr.folder_root(request.app.state.settings.root) / job_id
    if not (folder / "request.json").exists():
        raise ApiError(404, "not_found", f"No job {job_id!r}")
    return folder


def _job(state: wr.RunState) -> Job:
    return Job(job_id=state.folder.name, execution=state.execution, experiment=state.request.get("experiment", {}),
               carriers=state.request.get("carriers", []), done=state.done, total=state.total,
               committed=state.committed, retries=state.retries, evaluating=state.evaluating,
               current=state.current, attempts=state.attempts, elapsed_seconds=state.elapsed_seconds,
               remaining_seconds=state.remaining_seconds, output_run=state.output.name if state.output else None,
               error=state.error, log_tail=state.log_tail)


def _check_inline(root: Path, experiment: dict) -> None:
    """An unsaved configuration names only things that exist: a configured area, a built dataset of it, a known
    profile and backend (they reach the run process and its file paths)."""
    from bns_studio.api.common import AREA_ID, EXPERIMENT_ID, VARIANT_ID, study_areas
    area, variant = str(experiment.get("area", "")), str(experiment.get("variant", ""))
    problems = []
    if not AREA_ID.fullmatch(area) or area not in study_areas(root):
        problems.append("area")
    if not VARIANT_ID.fullmatch(variant) or not (root / "data" / "scenes" / area / variant / "scene.xml").is_file():
        problems.append("variant")
    if experiment.get("profile") not in ("preview", "standard", "custom"):
        problems.append("profile")
    if experiment.get("backend") not in ("cpu", "gpu"):
        problems.append("backend")
    if not EXPERIMENT_ID.fullmatch(str(experiment.get("experiment_id", ""))):
        problems.append("experiment_id")
    if problems:
        raise ApiError(422, "invalid_experiment", "Unknown or invalid values in the configuration",
                       {"fields": problems})


@router.post("", status_code=202, response_model=Job)
def create_job(body: JobRequest, request: Request) -> Job:
    root = request.app.state.settings.root
    if (body.experiment_id is None) == (body.experiment is None):
        raise ApiError(422, "invalid_request", "Give either experiment_id or experiment")
    if body.experiment_id is not None:
        try:
            experiment = xp.load(root, body.experiment_id).to_dict()
        except (FileNotFoundError, ValueError) as exc:
            raise ApiError(404, "not_found", f"No experiment {body.experiment_id!r}") from exc
    else:
        try:
            experiment = xp.Experiment.from_dict(body.experiment or {}).to_dict()
        except TypeError as exc:      # a required field is missing
            raise ApiError(422, "invalid_experiment", str(exc)) from exc
        _check_inline(root, experiment)
    known = {c["id"] for c in experiment.get("carriers", [])}
    unknown = [c for c in body.carriers if c not in known]
    if unknown:
        raise ApiError(422, "unknown_carrier", "Carriers not in the experiment", {"carriers": unknown})
    with _START:
        running = wr.active(root)
        if running is not None:        # one run at a time: traces share every core (docs/benchmarks.md)
            raise ApiError(409, "job_running", "A simulation is already running", {"job_id": running.folder.name})
        folder = wr.start(root, experiment, body.carriers, target=body.coverage_target)
    return _job(wr.state(folder))


@router.get("", response_model=list[Job])
def list_jobs(request: Request, limit: int = 20) -> list[Job]:
    out = []
    for folder in wr.history(request.app.state.settings.root)[:max(1, min(limit, 200))]:
        try:
            out.append(_job(wr.state(folder)))
        except (OSError, ValueError, KeyError):
            continue
    return out


@router.get("/{job_id}", response_model=Job)
def get_job(job_id: str, request: Request) -> Job:
    return _job(wr.state(_folder(request, job_id)))


@router.post("/{job_id}/cancel", response_model=Job)
def cancel_job(job_id: str, request: Request) -> Job:
    """Idempotent: asks the run to stop; committed traces stay in the cache."""
    folder = _folder(request, job_id)
    if wr.state(folder).running:
        wr.cancel(folder)
    return _job(wr.state(folder))
