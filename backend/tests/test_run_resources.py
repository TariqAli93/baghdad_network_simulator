"""Pre-execution resource check through the API: trace status reports what a run needs on this computer, and a job
that needs more memory than the computer has (or more disk than is free) is refused before anything is queued."""

from __future__ import annotations

import json

import pinned
import pytest
from pinned import pinned_demo  # noqa: F401  (fixture)
from studio_data import SCENE, TOKEN, needs

from bns.app import experiments as xp
from bns.app import resources as rs
from bns.runtime import PROJECT_ROOT
from bns.simulation.cache import PathGainCache

pytestmark = pytest.mark.usefixtures("pinned_demo")

H = {"x-csrf-token": TOKEN}
CACHE = PathGainCache(PROJECT_ROOT / "data" / "cache" / "pathgain")


def _demo() -> dict:
    needs(SCENE, "the study district's scene")
    return json.loads(pinned.demo_file().read_text(encoding="utf-8"))


def test_trace_status_reports_the_runs_resources(client):
    config = _demo()
    out = client.post("/api/v1/experiments/trace-status", json={"config": config}, headers=H)
    assert out.status_code == 200, out.text
    got = out.json()["resources"]
    e = xp.Experiment.from_dict(config)
    selected = [c["id"] for c in e.carriers if c.get("selected", True)]
    expected = rs.for_run(xp.context(PROJECT_ROOT, e), xp.stations(e), e.carriers, selected, CACHE.has)
    assert (got["cells"], got["carriers"], got["memory_bytes"]) == \
        (expected.cells, expected.carriers, expected.memory_bytes)
    assert got["memory_bytes"] > 0 and got["machine"]["memory_total_bytes"] > 0 and got["basis"]
    assert got["issues"] == []          # the 1 km² demonstration fits any computer that runs the studio


def test_a_job_this_computer_cannot_hold_is_refused_before_it_is_queued(client, monkeypatch):
    config = _demo()
    tiny = rs.Machine(memory_total_bytes=1024, memory_available_bytes=1024, disk_free_bytes=10**15)
    monkeypatch.setattr(rs, "machine", lambda folder: tiny)
    r = client.post("/api/v1/jobs", json={"experiment": config, "carriers": ["lte_1800"]}, headers=H)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "insufficient_resources"
    assert [i["code"] for i in error["details"]["issues"]] == ["insufficient_memory"]
    assert error["details"]["memory_bytes"] > 1024
    # nothing was queued (the supervisor adopts this computer's legacy run folders meanwhile: only queued jobs count)
    assert client.get("/api/v1/jobs", params={"state": "queued"}).json() == []


def test_free_memory_alone_never_refuses_a_job(client, monkeypatch):
    """Little free memory now is a warning in trace status; the job check does not refuse it."""
    config = _demo()
    busy = rs.Machine(memory_total_bytes=64 * 1024**3, memory_available_bytes=1024, disk_free_bytes=10**15)
    monkeypatch.setattr(rs, "machine", lambda folder: busy)
    status = client.post("/api/v1/experiments/trace-status", json={"config": config}, headers=H).json()
    assert [(i["code"], i["severity"]) for i in status["resources"]["issues"]] == [("memory_low", "warning")]
    from bns_studio.services import run_readiness

    stored = {"experiment": config, "carriers": ["lte_1800"]}
    assert [i["code"] for i in run_readiness.require_resources(PROJECT_ROOT, stored)["issues"]] == ["memory_low"]
