"""The durable job table: submission, transitions, cancellation and resumption (no thread, no polling here).

Every change is one short transaction that updates the job row under its optimistic revision
(`version_id_col`) and appends a `job_events` row and an `events` row (topic "job", bns_studio.database.events),
so the event stream only ever describes committed changes. A concurrent change of the same row (the supervisor
and a cancel request) makes one of them retry on the new revision.

The run itself is bns.app.workspace_runs: the supervisor (supervisor.py) starts it and follows its log; this
module never starts processes. Cancelling a running job writes the run's cancel file after the transition is
committed; the supervisor writes it again if a crash came in between.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from bns.app import workspace_runs as wr
from bns.storage import for_root
from bns_studio.database import Database
from bns_studio.database.events import publish
from bns_studio.database.models import Experiment, Job, JobCheckpoint, JobEvent, utcnow
from bns_studio.jobs import requests as rq
from bns_studio.jobs import states as st

TAIL = 30                                  # log lines in a job's description (the earlier API's log_tail)
LINE_TYPES = ("log", "attempt", "progress", "error")
LEGACY_PREFIX = "outputs/app_runs/workspace/"


class JobError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}


def retrying[T](fn: Callable[[], T], attempts: int = 6) -> T:
    """Run a unit of work again when another writer changed the job row first (optimistic revision)."""
    for i in range(attempts):
        try:
            return fn()
        except StaleDataError:
            if i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1))
    raise AssertionError("unreachable")


def seconds_between(start: str | None, end: str | None = None) -> float | None:
    if not start:
        return None
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end) if end else datetime.now(UTC)
        return max((b - a).total_seconds(), 0.0)
    except ValueError:
        return None


SCHEDULE_DAYS = 7


def schedule_time(value: str | None) -> str | None:
    """A job's not-before time in the table's format (UTC, milliseconds); refused (422) when it is not an ISO time
    with a zone or lies more than SCHEDULE_DAYS ahead. A past time means as soon as possible."""
    if value is None or value == "":
        return None
    try:
        t = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise JobError(422, "invalid_schedule", f"Not an ISO date and time: {value!r}") from exc
    if t.tzinfo is None:
        raise JobError(422, "invalid_schedule", "The start time needs a time zone (for example +03:00)")
    try:
        utc = t.astimezone(UTC)
        ahead = utc - datetime.now(UTC)
    except (OverflowError, ValueError) as exc:          # e.g. year 1 with a positive offset: below year 1 in UTC
        raise JobError(422, "invalid_schedule", f"Not a possible start time: {value!r}") from exc
    if ahead > timedelta(days=SCHEDULE_DAYS):
        raise JobError(422, "invalid_schedule", f"A job can be scheduled at most {SCHEDULE_DAYS} days ahead")
    return utc.isoformat(timespec="milliseconds")


def normalise_utc(value: str | None) -> str | None:
    """Legacy timestamps (microseconds) in the table's format (milliseconds, UTC), so they sort with the rest."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).astimezone(UTC).isoformat(timespec="milliseconds")
    except ValueError:
        return value


def brief(job: Job) -> dict[str, Any]:
    """The part of a job an event carries (enough to update a list without a request)."""
    return {"state": job.state, "execution": st.execution(job.state), "done": job.progress_done,
            "total": job.progress_total, "committed": job.committed, "retries": job.retries,
            "experiment_id": job.legacy_experiment_id, "output_run": job.output_run_key, "run_id": job.run_id,
            "resumed_from": job.resumed_from, "error": (job.error or "")[:500] or None}


class JobManager:
    def __init__(self, db: Database, root: Path, owner: str):
        self.db, self.root, self.owner = db, Path(root), owner
        self._submit = threading.Lock()      # check-then-insert of submissions is one step in this process

    # ------------------------------------------------------------------ transitions

    def transition(self, s: Session, job: Job, to: str, *, reason: str | None = None, **fields: Any) -> None:
        """Move `job` to state `to` inside the caller's session: row (optimistic revision), job event, stream event."""
        frm = job.state
        if to not in st.TRANSITIONS[frm]:
            raise JobError(409, "invalid_transition", f"A {frm} job cannot become {to}", {"from": frm, "to": to})
        job.state = to
        for key, value in fields.items():
            setattr(job, key, value)
        if to in st.TERMINAL and not job.finished_at:
            job.finished_at = utcnow()
        s.flush()                                   # UPDATE ... WHERE revision = old (StaleDataError on a race)
        payload = {"from": frm, "to": to, **({"reason": reason} if reason else {})}
        s.add(JobEvent(job_id=job.id, type="state", payload=payload))
        publish(s, "job", "job.state", job.id, revision=job.revision, payload={**payload, **brief(job)})

    def note(self, s: Session, job: Job, type_: str, payload: dict, *, stream: str | None = None) -> None:
        """A job event that is not a state change; `stream` also publishes it (event type) on the event stream."""
        s.add(JobEvent(job_id=job.id, type=type_, payload=payload))
        if stream:
            publish(s, "job", stream, job.id, revision=job.revision, payload={**payload, **brief(job)})

    # ------------------------------------------------------------------ submission

    def submit(self, request: dict, idempotency_key: str | None = None, *,
               resumed_from: str | None = None, not_before: str | None = None) -> tuple[Job, bool]:
        """(job, created). The same idempotency key returns its job (a different input under it is refused); a
        queued or running job with the same input hash is returned instead of a duplicate. `not_before` (A17): an
        ISO time with a zone, at most SCHEDULE_DAYS ahead; the job is not started before it (the schedule is not
        part of the input)."""
        digest = rq.input_hash(request)
        schedule = schedule_time(not_before)
        with self._submit:
            try:
                return self._submit_once(request, digest, idempotency_key, resumed_from, schedule)
            except IntegrityError:                  # another process inserted the same key first
                return self._submit_once(request, digest, idempotency_key, resumed_from, schedule)

    def _submit_once(self, request: dict, digest: str, key: str | None, resumed_from: str | None,
                     not_before: str | None = None) -> tuple[Job, bool]:
        with self.db.session() as s:
            if key:
                existing = s.scalar(select(Job).where(Job.idempotency_key == key))
                if existing is not None:
                    if existing.input_hash != digest:
                        raise JobError(409, "idempotency_conflict",
                                       "This Idempotency-Key was used for a different request",
                                       {"job_id": existing.id})
                    return existing, False
            duplicate = s.scalar(select(Job).where(Job.input_hash == digest, Job.state.in_(st.DUPLICATE_TARGETS))
                                 .order_by(Job.created_at.desc()).limit(1))
            if duplicate is not None:
                # the same job only for the same schedule (a running one counts as "now"); otherwise say which
                # identical job exists, never hand back one that waits nor drop a requested schedule silently
                same = duplicate.not_before == not_before or (duplicate.state != st.QUEUED and not_before is None)
                if not same:
                    raise JobError(409, "duplicate_scheduled",
                                   "An identical simulation is already " + (
                                       f"scheduled for {duplicate.not_before}" if duplicate.not_before else
                                       "queued or running") + ": cancel it first, or wait for it",
                                   {"job_id": duplicate.id, "not_before": duplicate.not_before})
                return duplicate, False
            legacy_id = (request.get("experiment") or {}).get("experiment_id") or request.get("experiment_id")
            # The area key is immutable. Historical runs remain readable, but new jobs must use an active area.
            from bns_studio.database import models as models
            from bns_studio.errors import ApiError
            from bns_studio.services import projects
            from bns_studio.services.area_lifecycle import require_available
            experiment = request.get("experiment") or {}
            owner = s.scalar(select(models.Experiment.project_id).where(models.Experiment.legacy_id == legacy_id))
            pinned = ((request.get("execution_snapshot") or {}).get("ownership") or {}).get("project_id")
            try:
                if pinned and pinned != owner:
                    raise ApiError(409, "project_mismatch",
                                   "The original network plan no longer belongs to this project")
                if owner:
                    projects.require_active(projects._get(s, owner))
                require_available(s, experiment.get("area", ""), owner)
            except ApiError as exc:
                raise JobError(409, "area_inactive", exc.message) from exc
            job = Job(kind=request.get("kind", rq.KIND), state=st.QUEUED, request=request, input_hash=digest,
                      idempotency_key=key, legacy_experiment_id=legacy_id,
                      experiment_id=self._experiment_row(s, legacy_id), resumed_from=resumed_from,
                      not_before=not_before)
            s.add(job)
            s.flush()
            payload = {"from": None, "to": st.QUEUED, **({"resumed_from": resumed_from} if resumed_from else {})}
            s.add(JobEvent(job_id=job.id, type="state", payload=payload))
            publish(s, "job", "job.created", job.id, revision=job.revision, payload={**payload, **brief(job)})
            return job, True

    @staticmethod
    def _experiment_row(s: Session, legacy_id: str | None) -> str | None:
        if not legacy_id:
            return None
        return s.scalar(select(Experiment.id).where(Experiment.legacy_id == legacy_id))

    # ------------------------------------------------------------------ cancel and resume

    def cancel(self, job_id: str) -> Job:
        """Idempotent. queued → cancelled at once; running → cancelling and the run's cancel file (the run stops
        when its current worker is stopped; committed traces stay in the cache). Cancelling, or a finished job:
        unchanged."""
        def op() -> tuple[Job, str | None]:
            with self.db.session() as s:
                job = self._load(s, job_id)
                folder = None
                if job.state == st.QUEUED:
                    self.transition(s, job, st.CANCELLED, reason="cancelled before it started",
                                    cancel_requested_at=utcnow())
                elif job.state == st.RUNNING:
                    self.transition(s, job, st.CANCELLING, reason="cancel requested", cancel_requested_at=utcnow())
                    folder = job.legacy_folder
                return job, folder

        job, folder = retrying(op)
        if folder:                                  # after the commit; the supervisor repeats it after a crash
            wr.cancel(for_root(self.root).recorded(folder))
        return job

    def resume(self, job_id: str, idempotency_key: str | None = None) -> tuple[Job, bool]:
        """A new queued job with the same request (failed, cancelled or interrupted jobs only). Traces the earlier
        run committed are in the cache, so the new run traces only what is still missing."""
        with self.db.session() as s:
            job = self._load(s, job_id)
            if job.state not in st.RESUMABLE:
                raise JobError(409, "not_resumable", f"A {job.state} job cannot be resumed", {"state": job.state})
            if not rq.complete(job.request):
                raise JobError(409, "not_resumable", "The original request of this run is not recorded")
            request = job.request
        return self.submit(request, idempotency_key, resumed_from=job_id)

    # ------------------------------------------------------------------ reading

    def _load(self, s: Session, job_ref: str) -> Job:
        job = s.get(Job, job_ref)
        if job is None and job_ref and "/" not in job_ref and "\\" not in job_ref:
            job = s.scalar(select(Job).where(Job.legacy_folder == LEGACY_PREFIX + job_ref))   # a legacy run id
        if job is None:
            raise JobError(404, "not_found", f"No job {job_ref!r}")
        return job

    def get(self, job_ref: str) -> Job:
        with self.db.session() as s:
            return self._load(s, job_ref)

    def list(self, limit: int = 20, state: str | None = None) -> list[Job]:
        with self.db.session() as s:
            q = select(Job).order_by(Job.created_at.desc(), Job.id.desc()).limit(limit)
            if state:
                q = q.where(Job.state == state)
            return list(s.scalars(q))

    def job_events(self, job_ref: str, after: int = 0, limit: int = 200) -> tuple[list[JobEvent], bool]:
        with self.db.session() as s:
            job = self._load(s, job_ref)
            rows = list(s.scalars(select(JobEvent).where(JobEvent.job_id == job.id, JobEvent.id > after)
                                  .order_by(JobEvent.id).limit(limit + 1)))
        return rows[:limit], len(rows) > limit

    def describe(self, jobs: list[Job]) -> list[dict[str, Any]]:
        """Jobs as the API returns them: the row, its attempts, log tail and checkpoints, and for a live run the
        run's own state (current trace, evaluating, remaining time) read from its folder."""
        ids = [j.id for j in jobs]
        attempts: dict[str, list[dict]] = defaultdict(list)
        tails: dict[str, list[str]] = defaultdict(list)
        checkpoints: dict[str, list[dict]] = defaultdict(list)
        resumed_by: dict[str, str] = {}
        if ids:
            with self.db.session() as s:
                for job_id, payload in s.execute(select(JobEvent.job_id, JobEvent.payload).where(
                        JobEvent.job_id.in_(ids), JobEvent.type == "attempt").order_by(JobEvent.id)):
                    if isinstance(payload.get("data"), dict):
                        attempts[job_id].append(payload["data"])
                rn = func.row_number().over(partition_by=JobEvent.job_id, order_by=JobEvent.id.desc()).label("rn")
                sub = (select(JobEvent.job_id, JobEvent.id, JobEvent.payload, rn)
                       .where(JobEvent.job_id.in_(ids), JobEvent.type.in_(LINE_TYPES)).subquery())
                for job_id, _, payload in s.execute(select(sub.c.job_id, sub.c.id, sub.c.payload)
                                                    .where(sub.c.rn <= TAIL).order_by(sub.c.job_id, sub.c.id)):
                    tails[job_id].append(str(payload.get("text", "")))
                for c in s.scalars(select(JobCheckpoint).where(JobCheckpoint.job_id.in_(ids))
                                   .order_by(JobCheckpoint.id)):
                    checkpoints[c.job_id].append({"ts": c.ts, "traces_committed": c.traces_committed,
                                                  "cached": c.cached, "to_trace": c.to_trace})
                for new_id, old_id in s.execute(select(Job.id, Job.resumed_from).where(Job.resumed_from.in_(ids))
                                                .order_by(Job.created_at)):
                    resumed_by[old_id] = new_id
        return [self._describe(j, attempts[j.id], tails[j.id], checkpoints[j.id], resumed_by.get(j.id)) for j in jobs]

    def _describe(self, j: Job, attempts: list[dict], tail: list[str], checkpoints: list[dict],
                  resumed_by: str | None) -> dict[str, Any]:
        current = remaining = None
        evaluating = False
        if j.state in st.LIVE and j.legacy_folder:
            try:
                run = wr.state(for_root(self.root).recorded(j.legacy_folder))
                current, evaluating, remaining = run.current, run.evaluating, run.remaining_seconds
            except (OSError, ValueError, KeyError):
                pass
        request = j.request or {}
        return {
            "job_id": j.id, "kind": j.kind, "state": j.state, "execution": st.execution(j.state),
            "experiment": rq.experiment_summary(request), "carriers": list(request.get("carriers") or []),
            "coverage_target": request.get("coverage_target"),
            "done": j.progress_done, "total": j.progress_total, "committed": j.committed, "retries": j.retries,
            "evaluating": evaluating, "current": current, "attempts": attempts,
            "elapsed_seconds": seconds_between(j.started_at, j.finished_at), "remaining_seconds": remaining,
            "output_run": j.output_run_key, "run_id": j.run_id, "error": j.error, "log_tail": tail,
            "input_hash": j.input_hash, "resumed_from": j.resumed_from, "resumed_by": resumed_by,
            "resumable": j.state in st.RESUMABLE and rq.complete(request) and resumed_by is None,
            "legacy_folder": j.legacy_folder, "pid": j.pid, "owner": j.owner, "created_at": j.created_at,
            "not_before": j.not_before,
            "started_at": j.started_at, "finished_at": j.finished_at, "heartbeat_at": j.heartbeat_at,
            "cancel_requested_at": j.cancel_requested_at, "revision": j.revision, "checkpoints": checkpoints,
        }
