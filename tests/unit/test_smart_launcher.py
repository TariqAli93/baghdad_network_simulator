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
