"""The legacy import behind REST (background thread, one at a time, reports) and the projects it creates."""

from __future__ import annotations

import json
import threading
import time

import migration_tree as mt
import pytest
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns_studio.main import create_app
from bns_studio.migration import importer
from bns_studio.settings import Settings

CSRF = {"X-CSRF-Token": TOKEN}


@pytest.fixture
def tree(tmp_path):
    return mt.build(tmp_path)


def _settings(tree, tmp_path) -> Settings:
    return Settings(root=tree, data_dir=tmp_path / "studio", static_dir=tmp_path / "dist", session_token=TOKEN)


@pytest.fixture
def client(tree, tmp_path, monkeypatch):
    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    with TestClient(create_app(_settings(tree, tmp_path)), base_url="http://127.0.0.1:8600") as c:
        yield c


def _wait(client, migration_id: str, timeout: float = 120.0) -> dict:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        body = client.get(f"/api/v1/migration/imports/{migration_id}").json()
        if body["state"] != "running":
            return body
        time.sleep(0.2)
    raise AssertionError(f"import {migration_id} did not finish in {timeout} s")


def test_an_import_through_the_api_fills_the_projects(client, tree):
    assert client.get("/api/v1/projects").json() == []                   # nothing imported yet
    assert client.post("/api/v1/migration/import").status_code == 403    # CSRF guard
    started = client.post("/api/v1/migration/import", headers=CSRF)
    assert started.status_code == 202
    mid = started.json()["migration_id"]
    report = _wait(client, mid)
    assert report["state"] == "completed" and report["imported"]["experiment"] == 4 and not report["errors"]
    assert report["checksums"] == [] and report["checksum_count"] > 0
    assert [p.rsplit(".", 1)[-1] for p in report["report_files"]] == ["md", "json"]
    assert client.get(f"/api/v1/migration/imports/{mid}", params={"checksums": True}).json()["checksums"]
    listed = client.get("/api/v1/migration/imports").json()
    assert listed[0]["migration_id"] == mid and listed[0]["imported"] > 0 and listed[0]["missing_artifacts"] >= 2

    projects = {p["legacy_area"]: p for p in client.get("/api/v1/projects").json()}
    assert set(projects) == {mt.AREA, "tahrir_bab_al_sharqi_v2"}
    district = projects[mt.AREA]
    assert district["counts"] == {"experiments": 3, "deleted_experiments": 1, "runs": 2, "invalid_runs": 0,
                                  "scene_builds": 1, "buildings": district["counts"]["buildings"]}
    assert district["counts"]["buildings"] > 2000 and district["study_areas"][0]["role"] == "study district"
    recorded = [json.loads((tree / mt.DEV / r / "manifest.json").read_text(encoding="utf-8"))["created_utc"]
                for r in (mt.MIXED_RUN, mt.PLAN_RUN)]
    recorded += [json.loads(p.read_text(encoding="utf-8"))["modified_utc"]
                 for p in (tree / "outputs" / "experiments").rglob("*.json")]
    assert district["last_activity"] == max(recorded)
    assert projects["tahrir_bab_al_sharqi_v2"]["counts"]["invalid_runs"] == 1

    detail = client.get(f"/api/v1/projects/{district['id']}").json()
    assert {e["legacy_id"] for e in detail["experiments"]} == {mt.MIXED, mt.VARIANT_EXP, mt.DEMO, mt.DELETED}
    assert [r["run_key"] for r in detail["runs"]] == sorted([mt.MIXED_RUN, mt.PLAN_RUN],
                                                            key=lambda k: k.rsplit("-", 1)[-1], reverse=True)
    [scene] = detail["scene_builds"]
    assert scene["variant"] == mt.VARIANT and scene["buildings_indexed"] == scene["building_count"]
    assert detail["study_areas"][0]["geometry_geojson"]["type"] == "Polygon"
    assert client.get("/api/v1/projects/no-such-project").status_code == 404
    assert client.get("/api/v1/migration/imports/01a2196b-0000-7000-8000-000000000000").status_code == 404


def test_one_import_at_a_time(client, monkeypatch):
    release = threading.Event()

    def slow(root, db, reports_dir, *, report, **kw):
        release.wait(30)
        report.state = "completed"
        report.write(reports_dir)
        return report

    monkeypatch.setattr(importer, "run_import", slow)
    first = client.post("/api/v1/migration/import", headers=CSRF)
    assert first.status_code == 202
    mid = first.json()["migration_id"]
    second = client.post("/api/v1/migration/import", headers=CSRF)
    assert second.status_code == 409
    assert second.json()["error"]["details"]["migration_id"] == mid
    assert client.get("/api/v1/migration/imports").json()[0]["state"] == "running"
    release.set()
    assert _wait(client, mid)["state"] == "completed"


def test_the_first_start_imports_in_the_background_once(tree, tmp_path, monkeypatch):
    monkeypatch.setenv("BNS_STUDIO_AUTO_IMPORT", "1")
    settings = _settings(tree, tmp_path)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        [item] = c.get("/api/v1/migration/imports").json()
        assert _wait(c, item["migration_id"])["state"] == "completed"
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:   # a restart: not again
        assert len(c.get("/api/v1/migration/imports").json()) == 1
        assert len(c.get("/api/v1/projects").json()) == 2


def _default_workspace(tree, monkeypatch) -> Settings:
    """The studio's own data folder (outputs/studio of the project root), where the first start used to import."""
    from bns_studio.api import migration

    monkeypatch.setattr(migration, "PROJECT_ROOT", tree, raising=False)     # the default-folder rule before Task 01
    return Settings(root=tree, data_dir=tree / "outputs" / "studio", static_dir=tree / "dist", session_token=TOKEN)


def test_a_fresh_workspace_starts_empty_without_importing(tree, monkeypatch):
    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    settings = _default_workspace(tree, monkeypatch)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        assert c.get("/api/v1/health").status_code == 200
        time.sleep(0.5)                                          # a background import would have reported by now
        assert c.get("/api/v1/migration/imports").json() == []
        assert c.get("/api/v1/projects").json() == []
        assert c.get("/api/v1/experiments").status_code == 200
    assert not (settings.data_dir / "migrations").exists() or not list((settings.data_dir / "migrations").iterdir())


def test_an_existing_workspace_keeps_its_imported_projects(tree, monkeypatch):
    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    settings = _default_workspace(tree, monkeypatch)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        mid = c.post("/api/v1/migration/import", headers=CSRF).json()["migration_id"]    # explicit import
        assert _wait(c, mid)["state"] == "completed"
        projects = c.get("/api/v1/projects").json()
    assert projects
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:        # a restart
        assert c.get("/api/v1/projects").json() == projects
        assert len(c.get("/api/v1/migration/imports").json()) == 1


def test_an_interrupted_import_resumes_by_default(tree, monkeypatch):
    from bns_studio.migration.report import Report

    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    settings = _default_workspace(tree, monkeypatch)
    Report(migration_id="01a22000-0000-7000-8000-000000000002", root=str(tree),
           database=str(settings.database_path)).write(settings.data_dir / "migrations")
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8600") as c:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            items = c.get("/api/v1/migration/imports").json()
            if len(items) == 2 and items[0]["state"] != "running":
                break
            time.sleep(0.2)
    assert [i["state"] for i in items] == ["completed", "interrupted"]
