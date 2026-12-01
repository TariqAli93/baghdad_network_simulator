"""Objective ordering, hard constraints and reproducible bounded search (test-only metric fixtures)."""
import pytest

from bns.optimization.objectives import Cancelled, rank, search


def metric(coverage, sinr=0, rate=1):
    return {"coverage": coverage, "sinr_p5_db": sinr, "rate_median_bps": rate, "spectral_efficiency": rate}


def test_objective_ordering():
    a, b = metric(.9, 2, 10), metric(.8, 8, 20)
    weights = [1, 1, 1]
    assert rank(a, 2, "coverage", .8, 4, weights) < rank(b, 1, "coverage", .8, 4, weights)
    assert rank(b, 1, "sinr", .8, 4, weights) < rank(a, 2, "sinr", .8, 4, weights)
    assert rank(b, 1, "rate", .8, 4, weights) < rank(a, 2, "rate", .8, 4, weights)
    assert rank(b, 1, "min_sites", .8, 4, weights) < rank(a, 2, "min_sites", .8, 4, weights)
    assert rank(a, 2, "min_sites", .85, 4, weights) < rank(b, 1, "min_sites", .85, 4, weights)
    with pytest.raises(ValueError):
        rank(a, 2, "unknown", .8, 4, weights)


def test_search_budget_spacing_reproducibility_and_degrading_additions():
    def evaluate(sel):
        assert not (0 in sel and 1 in sel)
        assert 3 not in sel
        return metric(.95 if sel == (0,) else .6 if len(sel) == 2 else .7)
    args = dict(objective="coverage", min_sites=1, max_sites=2, spacing=10, target=.9,
                budget=20, finalists=5, seed=4, weights=[1, 1, 1], preliminary=evaluate, full=evaluate)
    points = [(0, 0), (1, 0), (20, 0), (30, 0)]
    a = search(points, [True, True, True, False], **args)
    assert a == search(points, [True, True, True, False], **args)
    assert a["proposals"][0]["selection"] == [0]
    assert a["evaluations"] <= 20 and a["full_evaluations"] <= 5
    with pytest.raises(Cancelled):
        search(points, [True] * 4, **args, cancelled=lambda: True)


def test_full_grid_can_reverse_sample_ranking_and_report_unmet_target():
    a = search([(0, 0), (20, 0)], [True, True], objective="min_sites", min_sites=1, max_sites=1,
               spacing=0, target=.95, budget=2, finalists=2, seed=1, weights=[1, 1, 1],
               preliminary=lambda s: metric(.99 if s == (0,) else .8),
               full=lambda s: metric(.3 if s == (0,) else .9))
    assert a["proposals"][0]["selection"] == [1]
    assert a["proposals"][0]["violations"] == ["coverage_target"]



def test_required_sites_are_present_in_every_trial_and_conflicts_fail():
    seen = []
    def evaluate(sel):
        assert 1 in sel
        assert 2 not in sel
        seen.append(sel)
        return metric(.8 if len(sel) == 2 else .6)
    args = dict(objective="coverage", min_sites=1, max_sites=2, spacing=10, target=.8,
                budget=20, finalists=5, seed=4, weights=[1, 1, 1], preliminary=evaluate, full=evaluate)
    points = [(0, 0), (20, 0), (21, 0), (40, 0)]
    out = search(points, [True]*4, **args, required=[1])
    assert seen and out["proposals"] and all(1 in p["selection"] for p in out["proposals"])
    assert out["locked"] == [1]
    with pytest.raises(ValueError, match="spacing"):
        search(points, [True]*4, **args, required=[1, 2])
    with pytest.raises(ValueError, match="eligibility"):
        search(points, [True, False, True, True], **args, required=[1])
    with pytest.raises(Cancelled):
        search(points, [True]*4, **args, required=[1], cancelled=lambda: True)
