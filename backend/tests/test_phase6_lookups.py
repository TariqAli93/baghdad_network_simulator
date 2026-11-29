"""Phase 6: core lookups the design endpoints repeated on every request, remembered by what they read.

Measured on the development PC (docs/web-studio/phase6-backend.md): an evaluation answered from memory still took
135 ms because bns.app.experiments.overrides parsed four configuration files six times a request, and the
experiment list took 106 ms because bns.app.experiments.runs_of read every run manifest once per experiment. Both are
pure functions of files; they are remembered under the files' stamps (path, modification time, size), so a changed
file is read again and the answers stay those of the core.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace

import pinned
import pytest
from export_tree import config_root
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns.app import experiments as xp
from bns_studio.api.common import KeyedCache
from bns_studio.main import create_app
from bns_studio.services import design as dz
from bns_studio.settings import Settings


def demo() -> xp.Experiment:
    return xp.Experiment.from_dict(json.loads(pinned.demo_file().read_text(encoding="utf-8")))


def counting(monkeypatch, name: str) -> list:
    calls = []
    real = getattr(xp, name)

    def counted(*a, **k):
        calls.append(a[1:])
        return real(*a, **k)
    monkeypatch.setattr(xp, name, counted)
    return calls


def touch(path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")
    later = time.time() + 2
    os.utime(path, (later, later))


# ---------------------------------------------------------------- overrides
def test_overrides_are_the_cores_and_read_once_per_configuration_state(tmp_path, monkeypatch):
    root = config_root(tmp_path)
    e = demo()
    expected = xp.overrides(root, e)
    calls = counting(monkeypatch, "overrides")
    assert dz.overrides(root, e) == expected
    assert dz.overrides(root, e) == expected
    assert len(calls) == 1
    other = replace(e, rx_height_m=2.0)                     # another receiver height: another value
    assert dz.overrides(root, other) == xp.overrides(root, other) == {**expected, "rx_height_m": 2.0}
    custom = replace(e, profile="custom", cell_size_m=20.0, rays_per_site=200_000_000)
    assert dz.overrides(root, custom) == xp.overrides(root, custom)
    n = len(calls)
    touch(root / "configs" / "simulation.yaml", "\n# changed\n")          # a changed file is read again
    assert dz.overrides(root, e) == expected and len(calls) == n + 1


def test_overrides_hand_out_copies(tmp_path):
    root = config_root(tmp_path)
    a = dz.overrides(root, demo())
    a["rx_height_m"] = -1.0
    assert dz.overrides(root, demo()).get("rx_height_m") != -1.0


# ---------------------------------------------------------------- runs of an experiment
def run(root, name: str, experiment_id: str, created: str) -> None:
    folder = root / "outputs" / "runs" / "development" / name
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({"experiment": {"id": experiment_id}, "created_utc": created}),
                                          encoding="utf-8")


def test_runs_of_are_the_cores_and_read_again_when_a_run_is_added(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    run(root, "run-a", "exp-1", "2026-11-27T10:00:00+00:00")
    run(root, "run-b", "exp-2", "2026-11-27T11:00:00+00:00")
    calls = counting(monkeypatch, "runs_of")
    assert dz.runs_of(root, "exp-1") == ["run-a"] and dz.runs_of(root, "exp-1") == ["run-a"]
    assert len(calls) == 1
    stamps = dz.manifests(root)
    assert dz.runs_of(root, "exp-2", stamps) == ["run-b"] and len(calls) == 2
    run(root, "run-c", "exp-1", "2026-11-28T09:00:00+00:00")             # a new run: read again
    assert dz.runs_of(root, "exp-1") == ["run-c", "run-a"] == xp.runs_of(root, "exp-1")
    out = dz.runs_of(root, "exp-1")
    out.append("x")                                                        # callers get their own list
    assert dz.runs_of(root, "exp-1") == ["run-c", "run-a"]


def test_the_experiment_list_reads_each_experiments_runs_once(tmp_path, monkeypatch):
    folder = pinned.experiments_copy(tmp_path / "experiments")
    monkeypatch.setenv("BNS_EXPERIMENTS_DIR", str(folder))
    settings = Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    monkeypatch.setattr(dz, "_RUNS_OF", KeyedCache(size=256))          # nothing remembered by earlier tests
    calls = counting(monkeypatch, "runs_of")
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        first = c.get("/api/v1/experiments").json()
        n = len(calls)
        again = c.get("/api/v1/experiments").json()
    if not first:
        pytest.skip("no experiments on this computer")
    assert n == len(first) and len(calls) == n                  # the second list reads no manifest
    assert again == first
    for item in first:
        assert item["run_ids"] == xp.runs_of(settings.root, item["experiment_id"])


def test_a_remembered_evaluation_parses_no_configuration_file(monkeypatch):
    """The second identical evaluation request calls bns.app.experiments.overrides no more (it was the bulk of its
    time); its answer is unchanged."""
    from studio_data import SCENE, needs
    needs(SCENE, "the study district's scene")
    from bns.runtime import PROJECT_ROOT

    config = json.loads(pinned.demo_file().read_text(encoding="utf-8"))
    first = dz.evaluate(PROJECT_ROOT, config, "lte_1800")
    calls = counting(monkeypatch, "overrides")
    again = dz.evaluate(PROJECT_ROOT, config, "lte_1800")
    assert calls == []
    assert {k: v for k, v in again.items() if k != "seconds"} == {k: v for k, v in first.items() if k != "seconds"}


# ---------------------------------------------------------------- profiles of the live validation
def test_profiles_are_read_once_per_configuration_state(tmp_path, monkeypatch):
    from bns.simulation import experiment as ex

    root = config_root(tmp_path)
    expected = dz.profiles(root)
    calls = []
    real = ex.baseline_values
    monkeypatch.setattr(ex, "baseline_values", lambda r, p: (calls.append(p), real(r, p))[1])
    assert dz.profiles(root) == expected and calls == []
    expected["preview"]["status"] = "changed by a caller"
    assert dz.profiles(root)["preview"]["status"] != "changed by a caller"
    touch(root / "configs" / "simulation.yaml", "\n# changed\n")
    assert dz.profiles(root)["standard"]["rays_per_site"] == int(real(root, "standard")["rays_per_site"])
    assert sorted(calls) == ["preview", "standard"]


# ---------------------------------------------------------------- one experiment context for the Studio's requests
def test_detail_design_and_preview_share_one_loaded_context(tmp_path, monkeypatch):
    """Opening an experiment loaded its context three times (the detail's classification, the design endpoints, the
    preview: 0.16-0.3 s each); the three now share the design service's context (keyed by everything the core's
    loader reads), so it is loaded once."""
    from studio_data import SCENE, needs
    needs(SCENE, "the study district's scene")
    folder = pinned.experiments_copy(tmp_path / "experiments")
    monkeypatch.setenv("BNS_EXPERIMENTS_DIR", str(folder))
    settings = Settings(data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)
    config = json.loads(pinned.demo_file().read_text(encoding="utf-8"))
    config["rx_height_m"] = 1.75          # a context no other test has loaded in this process
    (folder / f"{pinned.DEMO}.json").write_text(json.dumps(config), encoding="utf-8")
    calls = counting(monkeypatch, "context")
    h = {"X-CSRF-Token": TOKEN}
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as c:
        detail = c.get(f"/api/v1/experiments/{pinned.DEMO}").json()
        assert detail["classification"] is not None, detail["classification_note"]
        assert c.post("/api/v1/experiments/trace-status", json={"config": config}, headers=h).status_code == 200
        r = c.post("/api/v1/preview", json={"config": config, "carrier_id": "lte_1800"}, headers=h)
        assert r.status_code == 200, r.text[:300]
    assert len(calls) == 1


_TICKS = iter(range(1, 10_000))


def _touch(path, text: str) -> None:
    """Write and give the file a modification time of its own: two same-size writes within one clock tick keep the
    same stamp (review m6), which is not what these tests are about."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000 + next(_TICKS) * 1_000_000_000))


def test_the_scene_key_covers_every_file_the_fingerprint_and_the_context_read(tmp_path):
    """Phase 6 review m8: the context and classification keys named only the scene's *.json and scene.xml; the scene
    fingerprint also hashes meshes/*.ply and the context reads buildings.geojson."""
    scene = tmp_path / "scene"
    for name in ("scene.xml", "scene_meta.json", "buildings.geojson", "meshes/b0.ply"):
        _touch(scene / name, "0")
    before = dz.scene_signature(scene)
    for name in ("meshes/b0.ply", "buildings.geojson", "scene.xml", "scene_meta.json"):
        _touch(scene / name, "1")
        after = dz.scene_signature(scene)
        assert after != before, name
        before = after
    _touch(scene / "meshes" / "b1.ply", "0")                     # a mesh added
    assert dz.scene_signature(scene) != before


def test_the_validation_key_follows_the_matlab_evidence(tmp_path):
    """Phase 6 review m8: the experiment detail's classification (Validated / Validation Pending) depends on the
    MATLAB comparisons (bns.analysis.readiness.matlab_evidence: validation/ and outputs/validation/); its key must
    change when a comparison or its case appears or changes."""
    root = tmp_path
    empty = dz.validation_signature(root)
    _touch(root / "outputs" / "validation" / "matlab" / "c1" / "comparison.json", "[]")
    one = dz.validation_signature(root)
    assert one != empty
    _touch(root / "outputs" / "validation" / "matlab" / "c1" / "case.json", "{}")
    two = dz.validation_signature(root)
    assert two != one
    _touch(root / "validation" / "matlab" / "c2" / "comparison.json", "[]")
    assert dz.validation_signature(root) != two
