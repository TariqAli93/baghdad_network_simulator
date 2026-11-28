"""Durable simulation jobs (Phase 2): a job table over the existing run control.

- states.py: the seven states and their transitions;
- requests.py: validation, the stored request and its canonical hash;
- runlog.py: the run's log.txt read line by line (bns.app.workspace_runs' protocol);
- manager.py: submission (idempotency key, duplicate input), cancel, resume, descriptions; one transaction per
  change, each with a job event and a stream event;
- supervisor.py: the one thread that starts queued jobs one at a time (bns.app.workspace_runs.start), follows the
  running one, recovers after a restart and adopts run folders started elsewhere.

The run process is never owned by the server: it is scripts/run_workspace.py in its own process group, tracing in
isolated workers (bns.runtime.run_isolated) whose traces are committed to the path-gain cache only by a clean exit.
"""

from __future__ import annotations

import os

from bns_studio.database.ids import uuid7
from bns_studio.jobs.manager import JobError, JobManager
from bns_studio.jobs.requests import RequestError
from bns_studio.jobs.supervisor import Supervisor


def instance_id() -> str:
    """An id of this server process (the `owner` of the jobs it supervises)."""
    return f"studio-{os.getpid()}-{uuid7()[-12:]}"


__all__ = ["JobError", "JobManager", "RequestError", "Supervisor", "instance_id"]
