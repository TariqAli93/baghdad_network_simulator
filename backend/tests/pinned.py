"""The demonstration experiment as committed (tests/fixtures), for tests that depend on its content.

outputs/experiments/demo-research-baseline-network.json is a working file: the user edits and simulates it in the
studio (on 2026-11-29 it was saved with four stations on another dataset). Tests that check the demonstration's
recorded runs, station or carriers read the committed version instead, so the user's work never breaks them; the
other experiments of the computer are copied as they are.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from bns.runtime import PROJECT_ROOT

DEMO = "demo-research-baseline-network"
FIXTURES = PROJECT_ROOT / "tests" / "fixtures"           # shared with the Streamlit page tests
LIVE_EXPERIMENTS = PROJECT_ROOT / "outputs" / "experiments"


def demo_file() -> Path:
    return FIXTURES / f"{DEMO}.json"


def source(path: Path) -> Path:
    """The pinned demonstration in place of the live file; any other path unchanged."""
    return demo_file() if Path(path).resolve() == (LIVE_EXPERIMENTS / f"{DEMO}.json").resolve() else Path(path)


def experiments_copy(dst: Path) -> Path:
    """dst holding the computer's experiment files, with the demonstration as committed."""
    dst.mkdir(parents=True, exist_ok=True)
    for f in LIVE_EXPERIMENTS.glob("*.json"):
        if f.name != f"{DEMO}.json":
            shutil.copy2(f, dst / f.name)
    shutil.copy2(demo_file(), dst / f"{DEMO}.json")
    return dst


@pytest.fixture
def pinned_demo(tmp_path, monkeypatch) -> Path:
    """The API's experiments folder (BNS_EXPERIMENTS_DIR) as a copy with the committed demonstration."""
    folder = experiments_copy(tmp_path / "pinned-experiments")
    monkeypatch.setenv("BNS_EXPERIMENTS_DIR", str(folder))
    return folder
