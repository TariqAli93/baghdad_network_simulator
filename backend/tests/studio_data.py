"""Values the backend tests share (a module of its own: `conftest` is ambiguous when the legacy suite runs too)."""

from __future__ import annotations

import pytest

from bns.runtime import PROJECT_ROOT

TOKEN = "test-token"
# the real data on disk (read-only); tests that need it are skipped where it is absent
STUDY_AREA = "tahrir_bab_al_sharqi_study"
VARIANT = "synthetic_urban-seed42+fp_3d_globfp"
EXPERIMENT = "demo-research-baseline-network"
SCENE = PROJECT_ROOT / "data" / "scenes" / STUDY_AREA / VARIANT


def needs(path, what: str = "data") -> None:
    if not path.exists():
        pytest.skip(f"{what} not on this computer: {path}")
