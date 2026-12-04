"""Regression coverage for the canonical launcher and read-only studio diagnostics."""
from __future__ import annotations

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from bns_studio import __main__ as launcher
from bns_studio.database.engine import head_revision
from bns_studio.settings import Settings

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def doctor(monkeypatch, tmp_path):
    settings = Settings(
        data_dir=tmp_path / "studio", static_dir=tmp_path / "dist",
        tiles_dir=tmp_path / "tiles",
    )
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, **kw: settings))
    monkeypatch.setattr(launcher, "_port_available", lambda port: True)
    spec = importlib.util.spec_from_file_location("installation_doctor", ROOT / "scripts" / "doctor.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, settings


def statuses(module):
    return {row["check"]: row["status"] for row in module.results}


def test_first_install_diagnostics_do_not_create_a_database(doctor):
    module, settings = doctor
    module.check_studio(quick=True)
    assert statuses(module)["studio database"] == "WARN"
    assert statuses(module)["studio frontend"] == "FAIL"
    assert statuses(module)["offline basemap"] == "WARN"
    assert not settings.data_dir.exists()


def test_diagnostics_read_existing_database_without_changing_it(doctor):
    module, settings = doctor
    settings.static_dir.mkdir()
    (settings.static_dir / "index.html").write_text("<html></html>", encoding="utf-8")
    settings.data_dir.mkdir()
    with closing(sqlite3.connect(settings.database_path)) as db:
        db.execute("CREATE TABLE alembic_version(version_num TEXT)")
        db.execute("INSERT INTO alembic_version VALUES (?)", (head_revision(),))
        db.commit()
    before = settings.database_path.read_bytes()
    module.check_studio(quick=True)
    result = statuses(module)
    assert result["studio database integrity"] == "PASS"
    assert result["studio database foreign keys"] == "PASS"
    assert result["studio database schema"] == "PASS"
    assert result["studio frontend"] == "PASS"
    assert settings.database_path.read_bytes() == before


def test_corrupt_database_is_reported_without_replacing_it(doctor):
    module, settings = doctor
    settings.data_dir.mkdir()
    settings.database_path.write_bytes(b"not a sqlite database")
    module.check_studio(quick=True)
    assert statuses(module)["studio database"] == "FAIL"
    assert settings.database_path.read_bytes() == b"not a sqlite database"


def test_single_supported_launcher_and_removed_legacy_ui():
    bat = ROOT / "start.bat"
    source = (ROOT / "scripts" / "launcher.py").read_text(encoding="utf-8")
    gui = (ROOT / "scripts" / "launcher_gui.py").read_text(encoding="utf-8")
    assert bat.is_file()
    assert "scripts\\launcher.py" in bat.read_text(encoding="utf-8")
    assert 'python_command("-m", "bns_studio"' in source
    assert "import launcher as core" in gui
    assert not list(ROOT.glob("*.ps1"))
    assert not list(ROOT.glob("*.cmd"))
    for retired in ("app", ".streamlit", "scripts/legacy", "tests/app", "requirements.lock"):
        assert not (ROOT / retired).exists(), retired


def test_every_required_distribution_file_is_tracked():
    """make_distribution fails when a required pattern matches nothing (e.g. a renamed launcher)."""
    import fnmatch
    import subprocess

    import yaml

    config = yaml.safe_load((ROOT / "configs" / "distribution.yaml").read_text(encoding="utf-8"))
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.splitlines()
    missing = [p for p in config.get("required") or [] if not any(fnmatch.fnmatch(f, p) for f in tracked)]
    assert not missing, missing
