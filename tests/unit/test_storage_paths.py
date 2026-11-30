"""The workspace path resolver (bns.storage): one place that says where user data lives."""

from __future__ import annotations

from pathlib import Path

import pytest

from bns import storage as wsp
from bns.storage import APP_ROOT, Workspace, WorkspaceError

KINDS = ("database", "study_areas", "raw", "datasets", "scenes", "runs", "cache", "maps", "exports", "backups")


@pytest.fixture(autouse=True)
def no_env(monkeypatch):
    monkeypatch.delenv(wsp.ENV, raising=False)


# ------------------------------------------------------------------ the default: the existing repository layout
def test_without_configuration_the_existing_repository_layout_is_used():
    ws = wsp.resolve()
    assert ws.layout == wsp.LEGACY and ws.root == APP_ROOT and ws.app_root == APP_ROOT
    # the paths every component used before the resolver existed (compatibility: nothing moves)
    assert ws.database == APP_ROOT / "outputs" / "studio" / "bns.sqlite"
    assert ws.studio_dir == APP_ROOT / "outputs" / "studio"
    assert ws.study_areas == APP_ROOT / "outputs" / "studio" / "areas"
    assert ws.raw == APP_ROOT / "data" / "raw"
    assert ws.datasets == APP_ROOT / "outputs" / "datasets"
    assert ws.scenes == APP_ROOT / "data" / "scenes"
    assert ws.runs == APP_ROOT / "outputs" / "runs"
    assert ws.cache == APP_ROOT / "data" / "cache"
    assert ws.pathgain_cache == APP_ROOT / "data" / "cache" / "pathgain"
    assert ws.kernel_cache == APP_ROOT / "data" / "cache" / "drjit"
    assert ws.work_dir == APP_ROOT / "data" / "cache" / "work"
    assert ws.maps == APP_ROOT / "data" / "tiles"
    assert ws.exports == APP_ROOT / "outputs" / "studio" / "artifacts"
    assert ws.backups == APP_ROOT / "outputs" / "studio" / "backups"
    assert ws.experiments == APP_ROOT / "outputs" / "experiments"
    assert ws.app_runs == APP_ROOT / "outputs" / "app_runs"
    assert ws.validation == APP_ROOT / "outputs" / "validation"
    # user areas were always appended to the research configuration in this layout
    # user areas go to the git-ignored studio folder; the tracked research file is only read (Task 06)
    assert ws.user_area_config == APP_ROOT / "outputs" / "studio" / "areas" / "study_area.yaml"
    assert ws.area_configs == (APP_ROOT / "configs" / "study_area.yaml", ws.user_area_config)


def test_a_tree_given_as_root_keeps_its_own_legacy_layout(tmp_path):
    ws = wsp.for_root(tmp_path)
    assert ws.layout == wsp.LEGACY and ws.root == tmp_path and ws.app_root == tmp_path
    assert ws.scenes == tmp_path / "data" / "scenes" and ws.runs == tmp_path / "outputs" / "runs"


def test_the_application_root_follows_the_configured_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv(wsp.ENV, str(tmp_path / "ws"))
    assert wsp.for_root(APP_ROOT) == wsp.resolve()
    assert wsp.for_root(APP_ROOT).layout == wsp.WORKSPACE


# ------------------------------------------------------------------ a workspace outside the repository
@pytest.mark.parametrize("name", ["workspace", "My Simulations", "مشاريع المحاكاة", "بيانات شبكة بغداد 2026"])
def test_a_workspace_outside_the_repository_with_spaces_and_arabic(tmp_path, monkeypatch, name):
    root = tmp_path / name
    monkeypatch.setenv(wsp.ENV, str(root))
    ws = wsp.resolve()
    assert ws.layout == wsp.WORKSPACE and ws.root == root.resolve() and ws.app_root == APP_ROOT
    for kind in KINDS:
        path = getattr(ws, kind)
        assert path.is_relative_to(ws.root), kind
        assert not path.is_relative_to(APP_ROOT), kind
    assert ws.database == ws.root / "studio" / "bns.sqlite"
    ws.ensure()
    for kind in KINDS:
        folder = getattr(ws, kind)
        assert (folder.parent if kind == "database" else folder).is_dir(), kind
    (ws.scenes / "area" / "v").mkdir(parents=True)
    (ws.scenes / "area" / "v" / "scene.xml").write_text("<scene/>", encoding="utf-8")
    assert ws.scene_dir("area", "v").joinpath("scene.xml").read_text(encoding="utf-8") == "<scene/>"
    assert ws.rel(ws.scene_dir("area", "v")) == "scenes/area/v"


def test_research_configuration_stays_in_the_application_and_user_areas_in_the_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv(wsp.ENV, str(tmp_path / "ws"))
    ws = wsp.resolve()
    assert ws.research_config("scenarios.yaml") == APP_ROOT / "configs" / "scenarios.yaml"
    assert ws.user_area_config == ws.root / "study_areas" / "study_area.yaml"
    assert ws.area_configs == (APP_ROOT / "configs" / "study_area.yaml", ws.user_area_config)


def test_raw_data_is_read_from_the_workspace_then_from_the_research_data(tmp_path, monkeypatch):
    monkeypatch.setenv(wsp.ENV, str(tmp_path / "ws"))
    ws = wsp.resolve()
    assert ws.raw_dirs == (ws.raw, APP_ROOT / "data" / "raw")
    committed = ws.find_raw("osm", "tahrir_bab_al_sharqi_v2.json")
    assert committed == APP_ROOT / "data" / "raw" / "osm" / "tahrir_bab_al_sharqi_v2.json"
    (ws.raw / "osm").mkdir(parents=True)
    own = ws.raw / "osm" / "my_area.json"
    own.write_text("{}", encoding="utf-8")
    assert ws.find_raw("osm", "my_area.json") == own
    assert ws.find_raw("osm", "absent.json") == ws.raw / "osm" / "absent.json"     # where a new file would go
    assert wsp.resolve().raw_dirs == (ws.raw, APP_ROOT / "data" / "raw")
    monkeypatch.delenv(wsp.ENV)
    assert wsp.resolve().raw_dirs == (APP_ROOT / "data" / "raw",)


def test_two_workspaces_share_no_storage(tmp_path):
    a = wsp.open_workspace(tmp_path / "a")
    b = wsp.open_workspace(tmp_path / "b")
    for kind in KINDS:
        pa, pb = getattr(a, kind), getattr(b, kind)
        assert not pa.is_relative_to(b.root) and not pb.is_relative_to(a.root), kind
    a.ensure()
    assert not b.root.exists()                           # opening and preparing one leaves the other untouched


def test_describe_names_every_storage_kind(tmp_path):
    described = wsp.open_workspace(tmp_path / "w").describe()
    assert set(KINDS) <= set(described) and described["layout"] == wsp.WORKSPACE
    assert all(isinstance(v, str) for v in described.values())


# ------------------------------------------------------------------ invalid paths
@pytest.mark.parametrize("value", ["", "   ", "relative/folder", "C:/a\tb"])
def test_unusable_workspace_values_are_refused(value, monkeypatch):
    monkeypatch.setenv(wsp.ENV, value)
    if not value.strip():
        assert wsp.resolve().layout == wsp.LEGACY           # an empty variable means "not configured"
        return
    with pytest.raises(WorkspaceError):
        wsp.resolve()


@pytest.mark.parametrize("part", ["NUL", "con", "COM1.txt", "LPT9", "bad|name", "what?", "trailing.", "trailing "])
def test_windows_unsafe_folder_names_are_refused(tmp_path, part):
    with pytest.raises(WorkspaceError):
        wsp.validate_root(str(tmp_path / part / "ws"))


def test_a_null_character_is_refused():
    with pytest.raises(WorkspaceError):
        wsp.validate_root("C:/a" + chr(0) + "b")                 # the environment itself cannot carry it


def test_a_file_is_not_a_workspace(tmp_path):
    f = tmp_path / "file.txt"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(WorkspaceError, match="not a folder"):
        wsp.validate_root(str(f))


@pytest.mark.parametrize("inside", [".", "src", "backend/bns_studio", "configs", "data/raw", "frontend"])
def test_the_application_code_and_research_configuration_are_not_a_workspace(inside):
    with pytest.raises(WorkspaceError):
        wsp.validate_root(str(APP_ROOT / inside))


def test_a_workspace_in_an_unrelated_folder_of_the_repository_parent_is_allowed(tmp_path):
    assert wsp.validate_root(str(tmp_path / "BNS workspace")) == (tmp_path / "BNS workspace").resolve()


def test_workspace_dataclass_refuses_an_unknown_layout(tmp_path):
    with pytest.raises(WorkspaceError):
        Workspace(root=tmp_path, layout="other")


def test_rel_names_paths_outside_both_roots_absolutely(tmp_path):
    ws = wsp.open_workspace(tmp_path / "w")
    assert ws.rel(APP_ROOT / "configs" / "scenarios.yaml") == "configs/scenarios.yaml"
    outside = Path(tmp_path / "elsewhere" / "x.json")
    assert ws.rel(outside) == outside.as_posix()


# ------------------------------------------------------------------ recorded paths (database provenance)
def test_record_keys_are_the_same_in_both_layouts(tmp_path, monkeypatch):
    legacy = wsp.resolve()
    ws = wsp.open_workspace(tmp_path / "w")
    cases = [("scenes", "area/osm/scene.xml", "data/scenes/area/osm/scene.xml"),
             ("runs", "development/run-1", "outputs/runs/development/run-1"),
             ("pathgain_cache", "00/abc.npz", "data/cache/pathgain/00/abc.npz"),
             ("app_runs", "workspace/2026", "outputs/app_runs/workspace/2026"),
             ("study_areas", "x.json", "outputs/studio/areas/x.json"),
             ("raw", "osm/x.json", "data/raw/osm/x.json"),
             ("experiments", "e.json", "outputs/experiments/e.json")]
    for kind, rest, key in cases:
        assert legacy.record_key(getattr(legacy, kind) / rest) == key, kind
        assert ws.record_key(getattr(ws, kind) / rest) == key, kind
        assert ws.recorded(key) == getattr(ws, kind) / rest, kind
        assert legacy.recorded(key) == APP_ROOT / key, kind
    assert ws.record_key(APP_ROOT / "configs" / "scenarios.yaml") == "configs/scenarios.yaml"
    assert ws.recorded("configs/scenarios.yaml") == APP_ROOT / "configs" / "scenarios.yaml"


def test_a_recorded_research_raw_file_is_found_in_the_application(tmp_path):
    ws = wsp.open_workspace(tmp_path / "w")
    key = "data/raw/osm/tahrir_bab_al_sharqi_v2.json"
    assert ws.recorded(key) == APP_ROOT / key
