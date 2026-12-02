"""The job supervisor: one thread that starts queued jobs one at a time and follows the running one.

- **One heavy job at a time.** A queued job starts only when no job of the table is running or cancelling and no
  workspace run of this computer is alive (bns.app.workspace_runs.active: runs started by the Streamlit page count).
  Traces share every core (docs/benchmarks.md).
- **The run is a detached process** (bns.app.workspace_runs.start: scripts/run_workspace.py in its own process
  group). It survives a closed browser and a stopped server; this thread only reads its folder (log.txt) and, for
  a cancellation, writes its cancel file.
- **Supervision** (about once a second): workspace_runs.state(folder) gives progress, committed traces, retries and
  the terminal line; every new log line becomes a job event (numbered by its line, so nothing is recorded twice,
  also across restarts); a checkpoint is recorded when the WORKLOAD line appears and whenever the committed-trace
  count changes; the heartbeat is refreshed; progress events are published at most every 0.5 s.
- **Terminal states**: DONE with OUTPUT → completed (the new run is imported and linked on a thread of its own, so
  a long import never holds the supervision or lets the lease expire);
  CANCELLED → cancelled; ERROR / Traceback, DONE without OUTPUT, or a process that ended without a final line →
  failed with the recorded error (the log stays in the job events).
- **Recovery at start**: running/cancelling jobs whose process is alive (control._alive: pid and start time, so a
  reused pid is not mistaken for the run) are re-attached; dead ones are completed / cancelled / failed from
  their log, or interrupted when the log has no final line. Workspace run folders that the table does not know yet
  (Streamlit runs, history) are adopted as jobs; a live one is then supervised. Completed jobs whose run was never
  linked (a stop between the end of the run and its import, a failed import, adopted runs) are imported and linked
  at start and after each adoption (once per job and server process).
- **A cancel that does not take effect**: a run still alive CANCEL_GRACE_SECONDS after its cancel request (its
  evaluation, which is not interruptible, hangs) is terminated with its worker processes (only the process whose pid
  and start time the job recorded) and the job is cancelled with the reason; committed traces stay in the cache.
- **Single supervisor**: a lease row in app_settings (owner, pid, process start time, heartbeat) taken by a
  compare-and-set UPDATE. A second server process on the same database finds a fresh lease held by a live process
  and stays passive (it serves the API and queues jobs; the owner starts them). The studio is meant to run as one
  server (`python -m bns_studio` refuses a second one on the same port); the lease covers a second port.
- **Shutdown** stops this thread and releases the lease; the run process continues and is re-attached on restart.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import psutil
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import OperationalError

from bns.app import control
from bns.app import workspace_runs as wr
from bns.storage import for_root
from bns_studio.database.events import publish
from bns_studio.database.models import Event, Job, JobCheckpoint, JobEvent, utcnow
from bns_studio.jobs import requests as rq
from bns_studio.jobs import runlog
from bns_studio.jobs import states as st
from bns_studio.jobs.manager import JobManager, brief, normalise_utc, retrying, seconds_between
from bns_studio.migration import lock as import_lock

log = logging.getLogger("bns_studio.jobs")

LOCK_KEY = "jobs.supervisor"
INTERVAL_SECONDS = 1.0
LEASE_SECONDS = 10.0
PROGRESS_EVENT_SECONDS = 0.5
ADOPT_SECONDS = 30.0
PRUNE_SECONDS = 600.0
KEEP_EVENTS = 50_000                 # the stream keeps this many events; an older Last-Event-ID gets `reset`
CANCEL_GRACE_SECONDS = 600.0         # a cancelled run still alive after this is terminated
RUN_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,239}")     # a run folder's name (no glob characters)
# compare-and-set of the lease: the update applies only if nobody changed the row since it was read
CAS = text("UPDATE app_settings SET value = :v, updated_at = :t WHERE key = :k AND value = :old")


def _process_started_utc() -> str:
    return datetime.fromtimestamp(psutil.Process().create_time(), UTC).isoformat()


def relative(root: Path, folder: Path) -> str:
    """The recorded name of a run-control folder: layout-independent (bns.storage.Workspace.record_key)."""
    return for_root(root).record_key(Path(folder).resolve())


def now_utc() -> str:
    """The time scheduled jobs are compared with (the table's format)."""
    return utcnow()


def server_holding(db) -> dict | None:
    """The lease record of a studio server process that is still alive on this database (whatever its heartbeat:
    a server between two ticks still uses the database), or None. A stopped server's record names a dead process."""
    try:
        with db.engine.connect() as c:
            raw = c.execute(text("SELECT value FROM app_settings WHERE key = :k"), {"k": LOCK_KEY}).scalar()
    except OperationalError:                        # no schema yet: no server has used this database
        return None
    try:
        held = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except ValueError:
        return None
    pid, started = int(held.get("pid") or 0), str(held.get("process_started_utc") or "")
    if pid and pid != os.getpid() and control._alive(pid, started):
        return held
    return None


def terminate_tree(pid: int, started_utc: str) -> bool:
    """Kill a run process and its worker processes, only if `pid` still names the process started at
    `started_utc` (a reused pid is never killed). True when it was killed."""
    try:
        proc = psutil.Process(int(pid))
        if abs(proc.create_time() - datetime.fromisoformat(started_utc).timestamp()) >= 30:
            return False
        procs = [*proc.children(recursive=True), proc]
    except (psutil.Error, ValueError, TypeError):
        return False
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=10)
    return True


def outcome(run: wr.RunState) -> tuple[str, str | None] | None:
    """(terminal state, error) from the run's log, or None while it has no final line."""
    if run.finished:
        if run.output or (run.request.get("trace_only") is True and run.workload is not None
                          and run.done >= run.total and not run.error and not run.cancelled):
            return st.COMPLETED, None
        return st.FAILED, "the run finished without writing a run folder (no OUTPUT line)"
    if run.cancelled:
        return st.CANCELLED, None
    if run.error:
        return st.FAILED, run.error
    return None


class Supervisor:
    def __init__(self, manager: JobManager, *, interval: float = INTERVAL_SECONDS):
        self.m, self.db, self.root, self.owner = manager, manager.db, manager.root, manager.owner
        self.interval = interval
        self.pid, self.started_utc = os.getpid(), _process_started_utc()
        self.is_owner = False
        self._recovered = False
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lines: dict[str, int] = {}          # log lines already recorded, per job
        self._committed: dict[str, int] = {}      # committed traces of the last checkpoint, per job
        self._published: dict[str, float] = {}    # time of the last progress event, per job
        self._pending: set[str] = set()           # progress recorded but not yet published (throttled)
        # None = never: time.monotonic() counts from boot, so a 0.0 default would hold the first adoption, prune or
        # progress event back for that long after a reboot
        self._last_adopt: float | None = None
        self._last_prune: float | None = None
        self._links: queue.Queue[tuple[str, Path]] = queue.Queue()    # finished runs to import and link
        self._linker: threading.Thread | None = None
        self._link_tried: set[str] = set()        # jobs the sweep has handed to the linker (once per process)
        self.ticks = 0
        self.last_error: str | None = None

    # ------------------------------------------------------------------ thread

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="bns-job-supervisor", daemon=True)
        self._linker = threading.Thread(target=self._link_loop, name="bns-run-linker", daemon=True)
        self._thread.start()
        self._linker.start()

    def stop(self, timeout: float = 15.0) -> None:
        self._stop.set()
        for thread in (self._thread, self._linker):
            if thread:
                thread.join(timeout)
        self._release()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
                self.last_error = None
            except Exception as exc:                # noqa: BLE001 - logged; the next tick tries again
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.exception("job supervisor tick failed")
            self._stop.wait(self.interval)

    def tick(self) -> None:
        self.ticks += 1
        if not self._acquire():
            self.is_owner, self._recovered = False, False
            return
        self.is_owner = True
        now = time.monotonic()
        if not self._recovered:
            self.recover()
            self.link_pending()
            self._recovered = True
        if self._last_adopt is None or now - self._last_adopt >= ADOPT_SECONDS:
            self.adopt()
            self.link_pending()
            self._last_adopt = now
        with self.db.session() as s:
            live = list(s.scalars(select(Job.id).where(Job.state.in_(st.LIVE)).order_by(Job.created_at)))
        for job_id in live:
            if self._stop.is_set():
                return
            try:
                retrying(lambda job_id=job_id: self.supervise(job_id))
            except Exception:                       # noqa: BLE001 - one job's problem never stops the others
                log.exception("supervising job %s failed", job_id)
        self.start_next()
        if self._last_prune is None or now - self._last_prune >= PRUNE_SECONDS:
            self.prune()
            self._last_prune = now

    # ------------------------------------------------------------------ lease

    def _acquire(self) -> bool:
        mine = {"owner": self.owner, "pid": self.pid, "process_started_utc": self.started_utc, "beat": time.time()}
        with self.db.engine.begin() as c:
            c.execute(text("INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (:k, :v, :t)"),
                      {"k": LOCK_KEY, "v": json.dumps({**mine, "beat": 0}), "t": utcnow()})
            raw = c.execute(text("SELECT value FROM app_settings WHERE key = :k"), {"k": LOCK_KEY}).scalar()
            try:
                held = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
            except ValueError:
                held = {}
            if held.get("owner") != self.owner and float(held.get("beat") or 0) > time.time() - LEASE_SECONDS \
                    and control._alive(int(held.get("pid") or 0), str(held.get("process_started_utc") or "")):
                return False                        # another live server holds a fresh lease
            done = c.execute(CAS, {"v": json.dumps(mine), "t": utcnow(), "k": LOCK_KEY, "old": raw})
            return done.rowcount == 1               # compare-and-set: a concurrent taker wins or we do

    def _release(self) -> None:
        try:
            with self.db.engine.begin() as c:
                raw = c.execute(text("SELECT value FROM app_settings WHERE key = :k"), {"k": LOCK_KEY}).scalar()
                held = json.loads(raw) if isinstance(raw, str) else {}
                if held.get("owner") == self.owner:
                    c.execute(CAS, {"v": json.dumps({**held, "beat": 0}), "t": utcnow(), "k": LOCK_KEY, "old": raw})
        except Exception:                           # noqa: BLE001 - the database may already be closed
            log.debug("lease release failed", exc_info=True)
        self.is_owner = False

    # ------------------------------------------------------------------ starting

    def start_next(self) -> str | None:
        """Start the oldest queued job when nothing runs; returns its id."""
        with self.db.session() as s:
            if s.scalar(select(func.count()).select_from(Job).where(Job.state.in_(st.LIVE))):
                return None
            due = or_(Job.not_before.is_(None), Job.not_before <= now_utc())     # scheduled jobs wait (A17)
            job_id = s.scalar(select(Job.id).where(Job.state == st.QUEUED, due).order_by(Job.created_at, Job.id)
                              .limit(1))
        if job_id is None:
            return None
        if wr.active(self.root) is not None:        # a run this table does not know yet (adopted soon)
            return None

        def claim() -> dict | None:
            with self.db.session() as s:
                job = s.get(Job, job_id)
                if job is None or job.state != st.QUEUED:
                    return None
                self.m.transition(s, job, st.RUNNING, owner=self.owner, started_at=utcnow(), heartbeat_at=utcnow())
                return job.request

        try:
            request = retrying(claim)
        except Exception:                           # noqa: BLE001 - e.g. cancelled at the same moment
            log.exception("claiming job %s failed", job_id)
            return None
        if request is None:
            return None
        try:
            extra = {"execution_snapshot": request["execution_snapshot"]} if request.get("execution_snapshot") else {}
            if request.get("trace_only"):
                extra["trace_only"] = True
            folder = wr.start(self.root, request["experiment"], list(request["carriers"]),
                              target=request.get("coverage_target"), **extra)
            started = json.loads((Path(folder) / "request.json").read_text(encoding="utf-8"))
        except Exception as exc:                    # noqa: BLE001 - recorded on the job
            message = f"the run could not be started: {exc}"

            def fail() -> None:
                with self.db.session() as s:
                    job = s.get(Job, job_id)
                    if job is not None and job.state in st.LIVE:
                        self.m.transition(s, job, st.FAILED, reason="the run could not be started", error=message)
            retrying(fail)
            return job_id
        rel = relative(self.root, folder)

        def record() -> None:
            with self.db.session() as s:
                job = s.get(Job, job_id)
                job.legacy_folder, job.pid = rel, int(started["pid"])
                job.process_started_utc, job.heartbeat_at = started["started_utc"], utcnow()
                s.flush()
                self.m.note(s, job, "started", {"folder": rel, "pid": job.pid,
                                                "process_started_utc": job.process_started_utc}, stream="job.started")

        retrying(record, attempts=20)
        self._lines[job_id], self._committed[job_id] = 0, -1
        return job_id

    # ------------------------------------------------------------------ following a run

    def _cursor(self, job_id: str) -> tuple[int, int]:
        """(lines recorded, committed traces at the last checkpoint): kept in memory, recovered from the tables."""
        if job_id not in self._lines or job_id not in self._committed:
            with self.db.session() as s:
                last = s.scalar(select(func.max(func.json_extract(JobEvent.payload, "$.line")))
                                .where(JobEvent.job_id == job_id))
                ckpt = s.scalar(select(JobCheckpoint.traces_committed).where(JobCheckpoint.job_id == job_id)
                                .order_by(JobCheckpoint.id.desc()).limit(1))
            self._lines.setdefault(job_id, 0 if last is None else int(last) + 1)
            # -1: no checkpoint yet, so the first one is written as soon as the WORKLOAD line appears
            self._committed.setdefault(job_id, -1 if ckpt is None else int(ckpt))
        return self._lines[job_id], self._committed[job_id]

    def supervise(self, job_id: str, *, recovering: bool = False) -> str | None:
        """Read the run folder of a live job and record what changed; returns the new terminal state, if any."""
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None or job.state not in st.LIVE:
                return None
            folder_rel, state = job.legacy_folder, job.state
            pid, started, cancel_at = job.pid, job.process_started_utc, job.cancel_requested_at
        if not folder_rel:                          # claimed; the start is being recorded by this thread
            return None
        folder = for_root(self.root).recorded(folder_rel)
        try:
            run = wr.state(folder)
        except (OSError, ValueError, KeyError) as exc:
            return self._finish(job_id, st.FAILED, f"the run folder cannot be read: {exc}", None, [], 0)
        result = outcome(run)
        if result is None and not run.running:
            run = wr.state(folder)                  # the process ended: its log is complete now
            result = outcome(run) or ((st.INTERRUPTED, "the run process ended while the server was stopped, "
                                       "without a final log line") if recovering else
                                      (st.FAILED, "the run process ended without a final log line"))
        start, _ = self._cursor(job_id)
        lines = runlog.read_lines(folder / "log.txt", start, complete_only=result is None)
        if result is not None:
            return self._finish(job_id, result[0], result[1], run, lines, start)
        if state == st.CANCELLING and not (folder / "cancel").exists():
            wr.cancel(folder)                       # a cancel committed just before a crash
        overdue = state == st.CANCELLING and (seconds_between(cancel_at) or 0.0) > CANCEL_GRACE_SECONDS
        if overdue and pid and started and terminate_tree(int(pid), started):
            reason = (f"terminated: the run was still running {int(CANCEL_GRACE_SECONDS)} s after the cancel request "
                      "(traces committed before stay in the cache)")
            return self._finish(job_id, st.CANCELLED, None, run, lines, start, reason=reason)
        self._progress(job_id, run, lines, start)
        return None

    def _record_lines(self, s, job: Job, lines: list[str], start: int) -> list[dict]:
        attempts = []
        for offset, line in enumerate(lines):
            kind, payload = runlog.event_payload(start + offset, line)
            s.add(JobEvent(job_id=job.id, type=kind, payload=payload))
            if kind == "attempt" and payload.get("data"):
                attempts.append(payload["data"])
        return attempts

    def _checkpoint(self, s, job: Job, run: wr.RunState, committed_before: int) -> bool:
        if run.workload is None or run.committed == committed_before:
            return False
        s.add(JobCheckpoint(job_id=job.id, traces_committed=run.committed,
                            cached=int(run.workload.get("cached", 0)), to_trace=int(run.workload.get("to_trace", 0)),
                            payload={"done": run.done, "total": run.total, "retries": run.retries,
                                     "jobs": int(run.workload.get("jobs", 0)), "attempts": len(run.attempts)}))
        return True

    def _progress(self, job_id: str, run: wr.RunState, lines: list[str], start: int) -> None:
        now = time.monotonic()
        _, committed_before = self._cursor(job_id)
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None or job.state not in st.LIVE:
                return
            attempts = self._record_lines(s, job, lines, start)
            values = (run.done, run.total, run.committed, run.retries)
            changed = values != (job.progress_done, job.progress_total, job.committed, job.retries)
            if changed:
                job.progress_done, job.progress_total, job.committed, job.retries = values
            checkpoint = self._checkpoint(s, job, run, committed_before)
            s.flush()                               # revision + 1 when the progress changed
            for a in attempts:                      # rare and important: never throttled
                publish(s, "job", "job.attempt", job.id, revision=job.revision, payload={**a, **brief(job)})
            if checkpoint:
                publish(s, "job", "job.checkpoint", job.id, revision=job.revision,
                        payload={"traces_committed": run.committed, **brief(job)})
            if changed or lines:
                self._pending.add(job_id)
            last = self._published.get(job_id)
            if job_id in self._pending and (last is None or now - last >= PROGRESS_EVENT_SECONDS):
                publish(s, "job", "job.progress", job.id, revision=job.revision,
                        payload={**brief(job), "current": run.current, "evaluating": run.evaluating,
                                 "lines": start + len(lines)})
                self._published[job_id] = now
                self._pending.discard(job_id)
            # the heartbeat is not a change of the job: written without the ORM, so the revision stays
            s.connection().execute(update(Job.__table__).where(Job.__table__.c.id == job_id)
                                   .values(heartbeat_at=utcnow(), owner=self.owner))
        self._lines[job_id] = start + len(lines)
        if checkpoint:
            self._committed[job_id] = run.committed

    def _finish(self, job_id: str, to: str, error: str | None, run: wr.RunState | None, lines: list[str],
                start: int, *, reason: str | None = None) -> str | None:
        _, committed_before = self._cursor(job_id)
        with self.db.session() as s:
            job = s.get(Job, job_id)
            if job is None or job.state not in st.LIVE:
                return None
            self._record_lines(s, job, lines, start)
            fields: dict = {"heartbeat_at": utcnow(), "error": error}
            if run is not None:
                fields.update(progress_done=run.done, progress_total=run.total, committed=run.committed,
                              retries=run.retries)
                self._checkpoint(s, job, run, committed_before)
                if run.output:
                    fields["output_run_key"] = Path(run.output).name
            if reason is None and to == st.COMPLETED and job.state == st.CANCELLING:
                reason = "the cancel came during evaluation, which is not interruptible; the run completed"
            elif reason is None:
                reason = error if to in (st.FAILED, st.INTERRUPTED) else None
            self.m.transition(s, job, to, reason=reason, **fields)
            output = Path(run.output) if run is not None and run.output else None
        self._lines[job_id] = start + len(lines)
        self._pending.discard(job_id)
        if to == st.COMPLETED and output is not None:
            self._link_later(job_id, output)
        return to

    # ------------------------------------------------------------------ importing finished runs

    def _link_later(self, job_id: str, run_folder: Path) -> None:
        """On the linker thread while the supervisor runs; at once when it is driven directly (tests, tools)."""
        if self._linker is not None and self._linker.is_alive():
            self._links.put((job_id, Path(run_folder)))
        else:
            self.link_run(job_id, Path(run_folder))

    def _link_loop(self) -> None:
        while not self._stop.is_set():
            try:
                job_id, folder = self._links.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.link_run(job_id, folder)
            except Exception:                       # noqa: BLE001 - logged; the next start's sweep tries again
                log.exception("linking the run of job %s failed", job_id)

    def run_folder(self, run_key: str) -> Path | None:
        """The run folder of a recorded output run key (outputs/runs/<mode>/<key>), or None."""
        if not RUN_KEY.fullmatch(run_key or ""):
            return None
        base = for_root(self.root).runs
        found = sorted(p for p in base.glob(f"*/{run_key}") if p.is_dir()) if base.is_dir() else []
        return found[0] if found else None

    def link_pending(self) -> int:
        """Completed jobs that recorded their output run but have none linked: handed to the linker, once per job
        and server process (a folder without a manifest is not retried at every adoption). Returns how many."""
        with self.db.session() as s:
            rows = [(j.id, j.output_run_key) for j in s.scalars(
                select(Job).where(Job.state == st.COMPLETED, Job.output_run_key.is_not(None), Job.run_id.is_(None))
                .order_by(Job.created_at))]
        n = 0
        for job_id, key in rows:
            if job_id in self._link_tried:
                continue
            self._link_tried.add(job_id)
            folder = self.run_folder(key)
            if folder is not None:
                self._link_later(job_id, folder)
                n += 1
        return n

    def link_run(self, job_id: str, run_folder: Path) -> str | None:
        """Import the finished run into the studio database (bns_studio.migration.importer.import_run) and record
        its id on the job. Deferred to a later sweep while another process imports into the database."""
        try:
            from bns_studio.migration import importer  # written by the migration engineer
            import_run = importer.import_run
        except (ImportError, AttributeError):
            def note_missing() -> None:
                with self.db.session() as s:
                    job = s.get(Job, job_id)
                    self.m.note(s, job, "note", {"text": "run recorded as output_run_key; not imported "
                                                         "(bns_studio.migration.importer.import_run is not available)"})
            retrying(note_missing)
            return None
        try:
            with import_lock.import_lock(self.db.path):
                result = import_run(self.db, self.root, Path(run_folder))
        except import_lock.ImportBusy:
            self._link_tried.discard(job_id)        # the next sweep tries again
            log.info("run of job %s not imported yet: another process is importing", job_id)
            return None
        except Exception as exc:                    # noqa: BLE001 - the run folder exists either way
            log.exception("importing run %s failed", run_folder)
            message = f"run import failed: {exc}"

            def note_failed() -> None:
                with self.db.session() as s:
                    job = s.get(Job, job_id)
                    self.m.note(s, job, "note", {"text": message})
            retrying(note_failed)
            return None
        run_id = result if isinstance(result, str) else getattr(result, "id", None) or (
            result.get("run_id") or result.get("id") if isinstance(result, dict) else None)
        if not run_id:
            return None

        def link() -> None:
            from bns_studio.database.models import Run
            with self.db.session() as s:
                job = s.get(Job, job_id)
                if s.get(Run, run_id) is None:
                    return
                job.run_id = run_id
                s.flush()
                self.m.note(s, job, "run_linked", {"run_id": run_id}, stream="job.run_linked")
        retrying(link)
        return run_id

    # ------------------------------------------------------------------ recovery and adoption

    def recover(self) -> dict[str, int]:
        """Jobs left running/cancelling by a stopped server: re-attach a live process, else settle them."""
        counts = {"reattached": 0, "settled": 0}
        with self.db.session() as s:
            jobs = [(j.id, j.legacy_folder, j.pid, j.process_started_utc, j.owner)
                    for j in s.scalars(select(Job).where(Job.state.in_(st.LIVE)))]
        for job_id, folder, pid, started, owner in jobs:
            if folder and pid and started and control._alive(int(pid), started):
                def attach(job_id=job_id, previous=owner) -> None:
                    with self.db.session() as s:
                        job = s.get(Job, job_id)
                        job.owner, job.heartbeat_at = self.owner, utcnow()
                        s.flush()
                        self.m.note(s, job, "reattached", {"previous_owner": previous, "pid": job.pid},
                                    stream="job.reattached")
                retrying(attach)
                counts["reattached"] += 1
            elif not folder:
                def lost(job_id=job_id) -> None:
                    with self.db.session() as s:
                        job = s.get(Job, job_id)
                        reason = "the server stopped before the run process was started or recorded"
                        self.m.transition(s, job, st.INTERRUPTED, reason=reason, error=reason)
                retrying(lost)
                counts["settled"] += 1
            else:
                retrying(lambda job_id=job_id: self.supervise(job_id, recovering=True))
                counts["settled"] += 1
        return counts

    def adopt(self) -> list[str]:
        """Workspace run folders the table does not know (started by the Streamlit page or before the studio had a
        job table) become jobs: state from their log; a live one is supervised from now on. Idempotent."""
        with self.db.session() as s:
            known = set(s.scalars(select(Job.legacy_folder).where(Job.legacy_folder.is_not(None))))
        adopted = []
        for folder in reversed(wr.history(self.root)):          # oldest first
            rel = relative(self.root, folder)
            if rel in known:
                continue
            try:
                run = wr.state(folder)
                request = rq.from_legacy(folder)
            except (OSError, ValueError, KeyError) as exc:
                log.warning("cannot adopt %s: %s", folder, exc)
                continue
            result = outcome(run)
            if result is None and not run.running:
                result = (st.INTERRUPTED, "the run process ended without a final log line (adopted)")
            state, error = result if result else (st.RUNNING, None)
            started = normalise_utc(run.request.get("started_utc"))
            lines = runlog.read_lines(folder / "log.txt", 0, complete_only=result is None)
            try:
                finished = None if result is None else normalise_utc(datetime.fromtimestamp(
                    (folder / "log.txt").stat().st_mtime, UTC).isoformat())
            except OSError:
                finished = started
            with self.db.session() as s:
                legacy_id = (request.get("experiment") or {}).get("experiment_id") or request.get("experiment_id")
                job = Job(kind=rq.KIND, state=state, request=request, input_hash=rq.input_hash(request),
                          legacy_experiment_id=legacy_id, experiment_id=JobManager._experiment_row(s, legacy_id),
                          legacy_folder=rel, pid=run.request.get("pid"),
                          process_started_utc=run.request.get("started_utc"),
                          owner=self.owner if result is None else None,
                          heartbeat_at=utcnow() if result is None else None,
                          progress_done=run.done, progress_total=run.total, committed=run.committed,
                          retries=run.retries, output_run_key=Path(run.output).name if run.output else None,
                          error=error, created_at=started or utcnow(), started_at=started, finished_at=finished)
                s.add(job)
                s.flush()
                s.add(JobEvent(job_id=job.id, type="adopted", payload={"folder": rel, "state": state}))
                self._record_lines(s, job, lines, 0)
                self._checkpoint(s, job, run, -1)
                publish(s, "job", "job.adopted", job.id, revision=job.revision, payload={"folder": rel, **brief(job)})
                job_id = job.id
            self._lines[job_id] = len(lines)
            self._committed[job_id] = run.committed if run.workload is not None else -1
            known.add(rel)
            adopted.append(job_id)
        return adopted

    # ------------------------------------------------------------------ the event stream's retention

    def prune(self, keep: int = KEEP_EVENTS) -> int:
        """Delete stream events older than the newest `keep` (the newest one always stays, so sequence numbers are
        never reused). A client asking for a pruned id is told to `reset`."""
        with self.db.session() as s:
            last = s.scalar(select(func.max(Event.seq)))
            if not last or last <= keep:
                return 0
            return s.execute(delete(Event).where(Event.seq <= last - keep)).rowcount or 0
