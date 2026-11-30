"""Launcher preflight, consent and revalidation, without installing anything."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def launch(monkeypatch):
    spec = importlib.util.spec_from_file_location("smart_launcher_test", ROOT / "scripts/launcher.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.delenv("BNS_STUDIO_PORT", raising=False)
    monkeypatch.setattr(module, "port_state", lambda port: 0)
    return module


@pytest.mark.parametrize("scenario,expected,actions", [
    ("ready", 0, ["inspect", "start"]),
    ("declined", 1, ["inspect", "confirm"]),
    ("repaired", 0, ["inspect", "confirm", "repair", "inspect", "start"]),
    ("still_missing", 1, ["inspect", "confirm", "repair", "inspect"]),
    ("repair_failed", 1, ["inspect", "confirm", "repair"]),
    ("check_only", 1, ["inspect"]),
    ("setup_only", 0, ["inspect", "confirm", "repair", "inspect"]),
    ("blocked", 1, ["inspect"]),
    ("running", 1, ["inspect"]),
])
def test_preflight_controls_all_startup_paths(launch, monkeypatch, scenario, expected, actions):
    events = []
    ready = [launch.Check("python", "PASS", "ready")]
    missing = [launch.Check("python", "MISSING", "needs sync")]
    blocked = [launch.Check("windows", "BLOCKED", "unsupported")]

    def inspect(**kwargs):
        events.append("inspect")
        if scenario == "blocked":
            return blocked
        if scenario == "ready" or ("repair" in events and scenario in ("repaired", "setup_only")):
            return ready
        return missing

    def confirm(message):
        events.append("confirm")
        return scenario != "declined"

    def repair(checks):
        events.append("repair")
        assert checks == missing
        if scenario == "repair_failed":
            raise launch.LaunchError("installation failed")

    def start(*args):
        events.append("start")
        assert args == ("-m", "bns_studio", "--port", "8600")
        return 0

    monkeypatch.setattr(launch, "inspect_environment", inspect)
    monkeypatch.setattr(launch, "confirm", confirm)
    monkeypatch.setattr(launch, "repair", repair)
    monkeypatch.setattr(launch, "python_command", start)
    if scenario == "running":
        monkeypatch.setattr(launch, "port_state", lambda port: 10)
    argv = ["--check"] if scenario == "check_only" else ["--setup"] if scenario == "setup_only" else []
    assert launch.main(argv) == expected
    assert events == actions


def test_existing_build_fingerprint_detects_changed_source(launch, monkeypatch, tmp_path):
    front = tmp_path / "frontend"
    dist = front / "dist"
    (front / "src").mkdir(parents=True)
    (dist / "assets").mkdir(parents=True)
    source = front / "src" / "main.ts"
    source.write_text("old", encoding="utf-8")
    (dist / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(launch, "FRONTEND", front)
    monkeypatch.setattr(launch, "DIST", dist)
    monkeypatch.setattr(launch, "STAMP", dist / ".bns-build")
    monkeypatch.delenv("BNS_STUDIO_STATIC", raising=False)
    assert not launch.built_frontend()
    launch.STAMP.write_text(launch.frontend_fingerprint(), encoding="ascii")
    assert launch.built_frontend()
    source.write_text("new", encoding="utf-8")
    assert not launch.built_frontend()


def test_missing_build_never_modifies_custom_static_directory(launch, monkeypatch, tmp_path):
    monkeypatch.setenv("BNS_STUDIO_STATIC", str(tmp_path / "external"))
    assert not launch.built_frontend()
    assert not (tmp_path / "external").exists()


def test_native_bundle_can_locate_project_without_using_cwd(launch, tmp_path):
    root = tmp_path / "project"
    bundle = root / "Baghdad Network Simulator"
    bundle.mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "frontend").mkdir()
    for path in ("pyproject.toml", "scripts/launcher.py", "frontend/package.json"):
        (root / path).touch()
    assert launch.project_root(bundle) == root
    assert launch.project_root(root) == root
    with pytest.raises(ValueError):
        launch.project_root(tmp_path)


def test_configured_root_updates_every_derived_path(launch, tmp_path):
    launch.configure_root(tmp_path)
    assert launch.ROOT == tmp_path
    assert launch.FRONTEND == tmp_path / "frontend"
    assert launch.PYTHON.parent.parent == tmp_path / ".venv"
    assert launch.STAMP == tmp_path / "frontend/dist/.bns-build"


def test_gui_repair_streams_subprocess_output(launch):
    lines = []
    token = launch.OUTPUT.set(lines.append)
    try:
        result = launch.run([sys.executable, "-c", "print('child output')"])
    finally:
        launch.OUTPUT.reset(token)
    assert result.returncode == 0
    assert "child output" in lines


def _software_ready(launch, monkeypatch, root):
    """A ready machine: every software probe passes, whatever research data the folder holds."""
    launch.configure_root(root)
    monkeypatch.delenv("BNS_STUDIO_STATIC", raising=False)
    monkeypatch.setenv("BNS_STUDIO_TILES", str(root / "data" / "tiles"))
    monkeypatch.setattr(launch.os, "name", "nt")
    monkeypatch.setattr(launch.sys, "getwindowsversion", lambda: type("V", (), {"major": 10})(), raising=False)
    monkeypatch.setattr(launch, "tool", lambda name: name)
    monkeypatch.setattr(launch, "tool_version", lambda name: (0, 9, 5))
    monkeypatch.setattr(launch, "llvm_path", lambda: root / "LLVM-C.dll")
    monkeypatch.setattr(launch, "built_frontend", lambda: True)
    monkeypatch.setattr(launch, "run", lambda *a, **k: launch.subprocess.CompletedProcess(a, 0, "", ""))
    launch.PYTHON.parent.mkdir(parents=True, exist_ok=True)
    launch.PYTHON.touch()


def test_an_empty_workspace_is_ready_without_research_scenes(launch, monkeypatch, tmp_path):
    _software_ready(launch, monkeypatch, tmp_path)
    assert not (tmp_path / "data").exists()                  # no scenes, datasets, database or basemap
    checks = launch.inspect_environment()
    assert launch.pending(checks) == []
    keys = {check.key for check in checks}
    assert keys <= {"windows", "uv", "python", "llvm", "frontend", "node", "pnpm", "build tools", "basemap", "gpu"}
    assert all(check.status in ("PASS", "INFO") for check in checks)
    assert not (tmp_path / "data").exists()                  # inspection creates nothing


def test_existing_research_scenes_do_not_change_readiness(launch, monkeypatch, tmp_path):
    _software_ready(launch, monkeypatch, tmp_path)
    empty = launch.inspect_environment()
    scene = tmp_path / "data/scenes/tahrir_bab_al_sharqi_v2/osm/scene.xml"
    scene.parent.mkdir(parents=True)
    scene.write_text("<scene/>", encoding="utf-8")
    assert launch.inspect_environment() == empty
    assert scene.read_text(encoding="utf-8") == "<scene/>"   # kept untouched


def test_startup_never_builds_or_downloads_research_data(launch):
    source = (ROOT / "scripts/launcher.py").read_text(encoding="utf-8")
    assert "build_dataset" not in source and "data/scenes" not in source
    assert not hasattr(launch, "DATASETS") and not hasattr(launch, "missing_datasets")


def test_an_empty_workspace_starts_the_server_after_the_software_check(launch, monkeypatch, tmp_path):
    _software_ready(launch, monkeypatch, tmp_path)
    started = []
    monkeypatch.setattr(launch, "python_command", lambda *args: started.append(args) or 0)
    assert launch.main([]) == 0
    assert started == [("-m", "bns_studio", "--port", "8600")]


def test_the_gui_lists_only_software_requirements():
    gui = (ROOT / "scripts/launcher_gui.py").read_text(encoding="utf-8")
    assert '"datasets"' not in gui and "Research scenes" not in gui
