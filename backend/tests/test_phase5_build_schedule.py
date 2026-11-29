"""A scene build competes for the CPU only with a simulation that runs now: a job that is running (or cancelling) or
queued and due blocks a build; a job scheduled for later (A17, jobs.not_before) does not (Phase 5 review)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from bns_studio.database import models as m
from bns_studio.errors import ApiError


def _stamp(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds")          # bns_studio.database.models.utcnow


def _job(studio, state: str, not_before: str | None) -> str:
    with studio.app.state.db.session() as s:
        job = m.Job(kind="workspace_run", state=state, request={}, input_hash="0" * 64, not_before=not_before)
        s.add(job)
        s.flush()
        return job.id


@pytest.mark.parametrize(("state", "offset", "blocks"), [
    ("queued", None, True),                      # queued without a schedule: starts as soon as it can
    ("queued", -60, True),                       # scheduled and due
    ("queued", 3 * 24 * 3600, False),            # scheduled three days ahead: not competing now
    ("running", None, True), ("cancelling", None, True),
    ("completed", None, False), ("failed", None, False)])
def test_only_a_running_or_due_job_blocks_a_scene_build(studio, state, offset, blocks):
    from bns_studio.jobs.supervisor import now_utc

    builds = studio.app.state.dataset_builds
    builds._cpu_free()                           # nothing queued: free
    not_before = None if offset is None else _stamp(datetime.now(UTC) + timedelta(seconds=offset))
    if not_before is not None:
        assert len(not_before) == len(now_utc())          # the table's format
    _job(studio, state, not_before)
    if blocks:
        with pytest.raises(ApiError) as e:
            builds._cpu_free()
        assert e.value.code == "simulation_running" and e.value.details["jobs"] == 1
    else:
        builds._cpu_free()
