"""compare() and the floor option of scripts/run_convergence.py on hand-made maps (no ray tracing)."""

import argparse
import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _script():
    spec = importlib.util.spec_from_file_location("run_convergence_test", ROOT / "scripts" / "run_convergence.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = _script()


def test_compare_counts_missed_and_spurious_cells_and_measures_the_overlap():
    ref = np.array([[1e-8, 1e-8, 1e-8, 0.0]])
    test = np.array([[1e-8, 2e-8, 0.0, 1e-9]])            # same, +3.01 dB, missed, spurious
    mask = np.ones_like(ref, dtype=bool)
    r = rc.compare(test, ref, mask)
    assert r["missed_share"] == pytest.approx(1 / 3)      # of the cells the reference reaches
    assert r["spurious_share"] == pytest.approx(1 / 3)    # of the cells the test map reaches
    assert r["cells_compared"] == 2
    assert r["max_abs_db"] == pytest.approx(10 * np.log10(2))
    assert r["median_abs_db"] == pytest.approx(10 * np.log10(2) / 2)


def test_compare_without_overlap_returns_no_metrics_and_a_reason():
    ref = np.array([[1e-8, 0.0]])
    test = np.array([[0.0, 1e-8]])
    r = rc.compare(test, ref, np.ones_like(ref, dtype=bool))
    assert r["cells_compared"] == 0
    assert r["median_abs_db"] is None and r["p95_abs_db"] is None and r["max_abs_db"] is None
    assert "no outdoor cell" in r["reason"]
    assert r["missed_share"] == 1.0 and r["spurious_share"] == 1.0


def test_a_case_without_metrics_never_meets_the_criterion():
    assert not rc.within_criterion({"p95_abs_db": None, "missed_share": 0.0}, 25)
    assert rc.within_criterion({"p95_abs_db": 2.0, "missed_share": 0.0}, 25)
    assert not rc.within_criterion({"p95_abs_db": 2.0, "missed_share": 0.05}, 25)


def test_floor_ray_count_parsing():
    assert rc.ray_count("2e9") == 2 * 10**9
    assert rc.ray_count("1000000000") == 10**9
    for bad in ("0", "-1e9", "1.5", "abc"):
        with pytest.raises((ValueError, argparse.ArgumentTypeError)):
            rc.ray_count(bad)
