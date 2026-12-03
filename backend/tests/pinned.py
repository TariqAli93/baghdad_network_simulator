"""The experiments tests depend on, as committed (tests/fixtures), never the user's working files.

outputs/experiments holds working files: the user edits, simulates, moves and deletes them in the studio (on 2026-11-29
the demonstration was saved with four stations on another dataset; on 2026-11-30 it and the acceptance experiments
were moved to outputs/experiments/.deleted). Tests that check the content of these experiments read the committed
copies instead, so the user's work never breaks them; the other experiments of the computer are copied as they are.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from bns.runtime import PROJECT_ROOT

DEMO = "demo-research-baseline-network"
MIXED = "exp-20261127T200551-acceptance-mixed-generation-netw-43a0"
VARIANT_RUN = "exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662"
PINNED = (DEMO, MIXED, VARIANT_RUN)
FIXTURES = PROJECT_ROOT / "tests" / "fixtures"           # shared with the Streamlit page tests
LIVE_EXPERIMENTS = PROJECT_ROOT / "outputs" / "experiments"


def demo_file() -> Path:
    return FIXTURES / f"{DEMO}.json"


def experiment_file(eid: str) -> Path:
    """The committed copy of a pinned experiment; any other experiment from the computer's experiments folder."""
    return FIXTURES / f"{eid}.json" if eid in PINNED else LIVE_EXPERIMENTS / f"{eid}.json"


def source(path: Path) -> Path:
    """The pinned copy in place of a live file of a pinned experiment; any other path unchanged."""
    path = Path(path)
    if path.parent.resolve() == LIVE_EXPERIMENTS.resolve() and path.stem in PINNED:
        return experiment_file(path.stem)
    return path


def experiments_copy(dst: Path) -> Path:
    """dst holding the computer's experiment files, with the pinned experiments as committed."""
    dst.mkdir(parents=True, exist_ok=True)
    for f in LIVE_EXPERIMENTS.glob("*.json"):
        if f.stem not in PINNED:
            shutil.copy2(f, dst / f.name)
    for eid in PINNED:
        shutil.copy2(experiment_file(eid), dst / f"{eid}.json")
    return dst


@pytest.fixture
def pinned_demo(tmp_path, monkeypatch) -> Path:
    """The API's experiments folder (BNS_EXPERIMENTS_DIR) as a copy with the committed pinned experiments."""
    folder = experiments_copy(tmp_path / "pinned-experiments")
    monkeypatch.setenv("BNS_EXPERIMENTS_DIR", str(folder))
    return folder
