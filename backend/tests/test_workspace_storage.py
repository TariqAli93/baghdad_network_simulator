"""Task 02: the studio on a workspace outside the repository (bns.storage), next to the unchanged legacy layout.

The application root is a temporary copy (area_tree.make_root) standing in for the repository, so nothing here can
write into the real configs/ or outputs/ even if the separation failed.
"""

from __future__ import annotations

import pytest
import yaml
from area_tree import H, make_root, tiny_area_body
from fastapi.testclient import TestClient
from studio_data import TOKEN

from bns import storage
from bns.geospatial.study_area import load_area_configs
from bns_studio.main import create_app
from bns_studio.settings import Settings


@pytest.fixture
def app_root(tmp_path, monkeypatch):
    root = make_root(tmp_path)
    monkeypatch.setattr(storage, "APP_ROOT", root)
    monkeypatch.delenv("BNS_STUDIO_AUTO_IMPORT", raising=False)
    for var in ("BNS_STUDIO_DATA", "BNS_STUDIO_TILES", "BNS_EXPERIMENTS_DIR"):
        monkeypatch.delenv(var, raising=False)
    return root


@pytest.fixture
def workspace(tmp_path, monkeypatch, app_root):
    folder = tmp_path / "مساحة العمل" / "BNS projects"          # Arabic and spaces, outside the application
    monkeypatch.setenv(storage.ENV, str(folder))
    return storage.resolve()


def _client(app_root):
    settings = Settings.from_env(root=app_root, static_dir=app_root / "dist", session_token=TOKEN)
    return settings, TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}")


def test_the_studio_keeps_its_database_and_maps_in_the_workspace(app_root, workspace):
    settings, client = _client(app_root)
    assert settings.data_dir == workspace.studio_dir and settings.tiles_dir == workspace.maps
    assert settings.database_path == workspace.database
    with client as c:
        assert c.get("/api/v1/health").json()["data_dir_writable"] is True
        assert c.get("/api/v1/projects").json() == []
        names = {a["name"] for a in c.get("/api/v1/study-areas").json()}
    assert workspace.database.is_file()
    assert names == set(load_area_configs(app_root))                 # the research areas stay visible
    assert not (app_root / "outputs").exists() and not (app_root / "data" / "scenes").exists()


def test_a_user_area_is_written_to_the_workspace_never_to_the_research_configuration(app_root, workspace):
    research = (app_root / "configs" / "study_area.yaml").read_bytes()
    _, client = _client(app_root)
    with client as c:
        r = c.post("/api/v1/study-areas", json=tiny_area_body("karrada_north"), headers=H)
        assert r.status_code == 201, r.text
        listed = {a["name"] for a in c.get("/api/v1/study-areas").json()}
    assert (app_root / "configs" / "study_area.yaml").read_bytes() == research
    user = yaml.safe_load(workspace.user_area_config.read_text(encoding="utf-8"))
    assert list(user["areas"]) == ["karrada_north"]
    assert (workspace.study_areas / "karrada_north.json").is_file()           # the creation record
    assert "karrada_north" in listed and "karrada_north" in load_area_configs(workspace)
    assert not (app_root / "outputs").exists()


def test_a_second_area_appends_to_the_workspace_file(app_root, workspace):
    _, client = _client(app_root)
    with client as c:
        for name in ("area_one", "area_two"):
            body = tiny_area_body(name)
            lon, lat = body["shape"]["center"]
            body["shape"]["center"] = [lon + (0.02 if name == "area_two" else 0), lat]
            assert c.post("/api/v1/study-areas", json=body, headers=H).status_code == 201
    written = yaml.safe_load(workspace.user_area_config.read_text(encoding="utf-8"))["areas"]
    assert list(written) == ["area_one", "area_two"]


def test_a_user_area_cannot_reuse_a_research_area_name(app_root, workspace):
    research_name = next(iter(load_area_configs(app_root)))
    _, client = _client(app_root)
    with client as c:
        r = c.post("/api/v1/study-areas", json=tiny_area_body(research_name), headers=H)
    assert r.status_code in (409, 422) and not workspace.user_area_config.exists()


def test_without_a_workspace_the_legacy_paths_are_unchanged_and_configs_stays_untouched(app_root):
    settings, client = _client(app_root)
    assert settings.data_dir == app_root / "outputs" / "studio"
    assert settings.tiles_dir == app_root / "data" / "tiles"
    research = (app_root / "configs" / "study_area.yaml").read_bytes()
    with client as c:
        assert c.post("/api/v1/study-areas", json=tiny_area_body("legacy_area"), headers=H).status_code == 201
    assert (app_root / "configs" / "study_area.yaml").read_bytes() == research       # Task 06: never written
    user = yaml.safe_load((app_root / "outputs" / "studio" / "areas" / "study_area.yaml").read_text(encoding="utf-8"))
    assert list(user["areas"]) == ["legacy_area"]
    assert (app_root / "outputs" / "studio" / "areas" / "legacy_area.json").is_file()
    assert "legacy_area" in load_area_configs(app_root)


def test_an_invalid_workspace_stops_the_settings_with_a_clear_error(app_root, monkeypatch):
    monkeypatch.setenv(storage.ENV, "relative/folder")
    with pytest.raises(storage.WorkspaceError, match="absolute"):
        Settings.from_env(root=app_root)


def test_two_isolated_workspaces_do_not_see_each_other(app_root, tmp_path, monkeypatch):
    for name, area in (("first", "area_first"), ("second", None)):
        monkeypatch.setenv(storage.ENV, str(tmp_path / name))
        _, client = _client(app_root)
        with client as c:
            if area:
                assert c.post("/api/v1/study-areas", json=tiny_area_body(area), headers=H).status_code == 201
            names = {a["name"] for a in c.get("/api/v1/study-areas").json()}
        assert ("area_first" in names) == (name == "first")
    assert (tmp_path / "first" / "studio" / "bns.sqlite").is_file()
    assert (tmp_path / "second" / "studio" / "bns.sqlite").is_file()


def test_an_imported_snapshot_is_raw_data_of_the_workspace(app_root, workspace):
    from area_tree import tiny_osm_xml

    raw_before = sorted(p.name for p in (app_root / "data" / "raw" / "osm").iterdir())
    _, client = _client(app_root)
    with client as c:
        assert c.post("/api/v1/study-areas", json=tiny_area_body("raw_area"), headers=H).status_code == 201
        r = c.post("/api/v1/study-areas/raw_area/snapshots", params={"format": "osm_xml"}, headers=H,
                   files={"file": ("export.osm", tiny_osm_xml(), "application/octet-stream")})
        assert r.status_code == 201, r.text
        assert c.get("/api/v1/study-areas/raw_area/snapshot").status_code == 200
    assert sorted(p.name for p in (app_root / "data" / "raw" / "osm").iterdir()) == raw_before
    assert {"raw_area.json", "raw_area.meta.json"} <= {p.name for p in (workspace.raw / "osm").iterdir()}
