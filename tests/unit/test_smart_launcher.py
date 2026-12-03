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

    def repair(checks, *, dev=False):
        assert not dev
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


def test_dev_preflight_uses_installed_vite_dependencies_not_a_production_build(launch, monkeypatch, tmp_path):
    _software_ready(launch, monkeypatch, tmp_path)
    vite_package = launch.FRONTEND / "node_modules" / "vite" / "package.json"
    vite_package.parent.mkdir(parents=True)
    vite_package.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(launch, "tool_version", lambda name: {
        "uv": (0, 9, 5), "node": (22, 12, 0), "pnpm": (10, 0, 0),
    }.get(name))
    monkeypatch.setattr(launch, "built_frontend",
                        lambda: (_ for _ in ()).throw(AssertionError("dev mode must not check dist")))

    checks = launch.inspect_environment(dev=True)

    assert not launch.pending(checks)
    assert "frontend" not in {check.key for check in checks}
    assert next(check for check in checks if check.key == "frontend dependencies").status == "PASS"


def test_dev_entry_point_prepares_without_building_then_starts_dev(launch, monkeypatch):
    started = []
    checks = [launch.Check("python", "PASS", "ready")]
    monkeypatch.setattr(launch, "inspect_environment",
                        lambda **kwargs: checks if kwargs == {"force_build": False, "dev": True} else [])
    monkeypatch.setattr(launch, "run_dev", lambda port, *, no_browser:
                        started.append((port, no_browser)) or 0)

    assert launch.main(["--dev", "--port", "8765", "--no-browser"]) == 0
    assert started == [(8765, True)]


def test_dev_repair_installs_frontend_dependencies_without_building(launch, monkeypatch):
    calls = []
    monkeypatch.setattr(launch, "tool", lambda name: name)
    monkeypatch.setattr(launch, "tool_version", lambda name: {
        "node": (22, 12, 0), "pnpm": (10, 0, 0),
    }.get(name))
    monkeypatch.setattr(launch, "require", lambda argv, **kwargs: calls.append((argv, kwargs)))

    launch.repair([launch.Check("frontend dependencies", "MISSING", "Run pnpm install")], dev=True)

    assert calls == [(["pnpm", "install", "--frozen-lockfile"], {"cwd": launch.FRONTEND})]


def test_dev_starts_both_servers_proxies_to_backend_and_opens_after_readiness(launch, monkeypatch):
    events = []
    children = []

    class Process:
        returncode = None

        def poll(self):
            return self.returncode

    def popen(command, **kwargs):
        process = Process()
        children.append((command, kwargs, process))
        return process

    monkeypatch.setattr(launch, "port_state", lambda port: 0)
    monkeypatch.setattr(launch, "tool", lambda name: "pnpm.cmd" if name == "pnpm" else name)
    monkeypatch.setattr(launch, "env", lambda: {"PATH": "test"})
    monkeypatch.setattr(launch.subprocess, "Popen", popen)
    monkeypatch.setattr(launch, "wait_for_dev_servers", lambda backend, vite, port:
                        events.append(("ready", backend, vite, port)))
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: events.append(("browser", url)))
    monkeypatch.setattr(launch.time, "sleep", lambda _seconds: (_ for _ in ()).throw(KeyboardInterrupt()))
    monkeypatch.setattr(launch, "_stop_dev_processes", lambda processes: events.append(("stop", len(processes))))

    with pytest.raises(KeyboardInterrupt):
        launch.run_dev(8765)

    backend_command, backend_kwargs, backend = children[0]
    vite_command, vite_kwargs, vite = children[1]
    assert backend_command == [str(launch.PYTHON), "-m", "bns_studio", "--port", "8765", "--no-browser"]
    assert backend_kwargs["env"]["BNS_STUDIO_DEV_ORIGIN"] == "http://127.0.0.1:5173"
    assert vite_command == ["pnpm.cmd", "dev"]
    assert vite_kwargs["cwd"] == launch.FRONTEND
    assert vite_kwargs["env"]["BNS_STUDIO_BACKEND"] == "http://127.0.0.1:8765"
    assert events[0] == ("ready", backend, vite, 8765)
    assert events[1] == ("browser", "http://127.0.0.1:5173/")
    assert events[2] == ("stop", 2)


def test_dev_refuses_to_reuse_backend_that_does_not_allow_vite_origin(launch, monkeypatch):
    monkeypatch.setattr(launch, "port_state", lambda port: 0 if port == launch.DEV_PORT else 10)
    monkeypatch.setattr(launch, "_backend_allows_dev_origin", lambda port: False)

    with pytest.raises(launch.LaunchError, match="Stop it, then restart --dev"):
        launch.run_dev(8600)


def test_dev_shutdown_stops_the_process_group(launch):
    options = ({"creationflags": launch.subprocess.CREATE_NEW_PROCESS_GROUP} if launch.os.name == "nt"
               else {"start_new_session": True})
    process = launch.subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], **options)
    try:
        launch._stop_dev_processes([("test", process)])
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


def test_the_gui_lists_only_software_requirements():
    gui = (ROOT / "scripts/launcher_gui.py").read_text(encoding="utf-8")
    assert '"datasets"' not in gui and "Research scenes" not in gui
