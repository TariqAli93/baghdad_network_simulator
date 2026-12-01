"""Concurrent requests against a real server (uvicorn in a thread, httpx from several threads at once, released by
a barrier): the end-to-end suite runs its files one after another, so the application's own concurrency rules are
tested here, where requests really overlap (Phase 4 closure).

- two saves of one experiment from the same version: exactly one is written, the other answers 409;
- identical simulation requests: one job;
- two study areas with the same name: one is created, the configuration file stays valid with one entry;
- many artifact publications at once: the index loses none of them.
"""

from __future__ import annotations

import shutil
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pinned
import pytest
import uvicorn
import yaml
from area_tree import make_root, tiny_area_body
from studio_data import TOKEN

from bns_studio.main import create_app
from bns_studio.services import areas as area_service
from bns_studio.settings import Settings

H = {"X-CSRF-Token": TOKEN}
DEMO = "demo-research-baseline-network"
N = 6


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Live:
    def __init__(self, settings: Settings):
        self.app = create_app(settings)
        self.app.state.jobs_autostart = False               # nothing runs: only the requests are under test
        self.port = settings.port
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning",
                                                    timeout_graceful_shutdown=1))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self) -> Live:
        self.thread.start()
        for _ in range(400):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("the server did not start")

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(10)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"


def together(n: int, fn):
    """Run fn(i) in n threads released at the same moment; the results in order."""
    barrier = threading.Barrier(n)

    def go(i):
        barrier.wait()
        return fn(i)
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(go, range(n)))


@pytest.fixture
def live_demo(tmp_path, monkeypatch):
    experiments = tmp_path / "experiments"
    experiments.mkdir()
    shutil.copy(pinned.demo_file(), experiments)                 # the demonstration as committed
    monkeypatch.setenv("BNS_EXPERIMENTS_DIR", str(experiments))
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    settings = Settings(port=_free_port(), data_dir=tmp_path / "studio", static_dir=tmp_path / "dist",
                        session_token=TOKEN)
    with Live(settings) as live:
        yield live, experiments


def test_two_saves_from_the_same_version_write_once(live_demo):
    live, experiments = live_demo
    with httpx.Client(timeout=60) as http:
        detail = http.get(live.url(f"/api/v1/experiments/{DEMO}")).json()
    base = {"base_modified_utc": detail["config"]["modified_utc"], "base_sha256": detail["sha256"]}

    def save(i):
        config = {**detail["config"], "name": f"edited by tab {i}"}
        with httpx.Client(timeout=60) as http:
            return http.put(live.url(f"/api/v1/experiments/{DEMO}"), json={"config": config, **base}, headers=H)
    answers = together(N, save)
    codes = sorted(r.status_code for r in answers)
    assert codes.count(200) == 1 and codes.count(409) == N - 1, codes
    won = next(i for i, r in enumerate(answers) if r.status_code == 200)
    conflict = next(r for r in answers if r.status_code == 409).json()["error"]
    assert conflict["code"] == "experiment_conflict"
    on_disk = yaml.safe_load((experiments / f"{DEMO}.json").read_text(encoding="utf-8"))
    assert on_disk["name"] == f"edited by tab {won}"                       # exactly the winner's edit, whole


def test_identical_simulation_requests_make_one_job(live_demo):
    live, _ = live_demo

    def submit(i):
        with httpx.Client(timeout=60) as http:
            return http.post(live.url("/api/v1/jobs"), json={"experiment_id": DEMO, "carriers": ["lte_1800"]},
                             headers=H)
    answers = together(N, submit)
    assert all(r.status_code == 202 for r in answers), [r.text for r in answers]
    assert len({r.json()["job_id"] for r in answers}) == 1
    with httpx.Client(timeout=60) as http:
        jobs = http.get(live.url("/api/v1/jobs?limit=50")).json()
    assert len([j for j in jobs if j["state"] == "queued"]) == 1


def test_two_study_areas_with_one_name_create_one(tmp_path, monkeypatch):
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "0")
    root = make_root(tmp_path / "base")
    settings = Settings(root=root, port=_free_port(), data_dir=tmp_path / "studio", static_dir=tmp_path / "dist",
                        session_token=TOKEN)
    with Live(settings) as live:
        def create(i):
            with httpx.Client(timeout=120) as http:
                return http.post(live.url("/api/v1/study-areas"), json=tiny_area_body("race_area"), headers=H)
        answers = together(4, create)
    codes = sorted(r.status_code for r in answers)
    assert codes.count(201) + codes.count(200) == 1 and all(c in (200, 201, 409) for c in codes), \
        [(r.status_code, r.text[:120]) for r in answers]
    text = area_service.config_path(root).read_text(encoding="utf-8")
    assert yaml.safe_load(text)["areas"]["race_area"] and text.count("race_area:") == 1


def test_many_artifacts_published_at_once_are_all_recorded(tmp_path):
    from bns_studio.artifacts import ArtifactStore
    store = ArtifactStore(tmp_path / "artifacts")

    def publish(i):
        staged = store.stage("report", f"r{i}.txt")
        Path(staged).write_bytes(f"report {i}".encode())
        return store.publish(staged, meta={"run_id": f"run-{i}"})
    made = together(12, publish)
    assert len({a.id for a in made}) == 12
    assert {a.id for a in store.all()} == {a.id for a in made}
    again = together(4, lambda i: publish(0))                              # the same content, name and run
    assert {a.id for a in again} == {made[0].id} and len(store.all()) == 12
