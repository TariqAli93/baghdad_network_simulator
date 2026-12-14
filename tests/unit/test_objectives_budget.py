"""Bounded subset search (bns.optimization.objectives): the budget reaches max_sites, the min_sites objective stops
growing at the first feasible size and full-grid checks the best set of the sizes next to it. Test-only metrics."""

from bns.optimization.objectives import search


def metric(coverage):
    return {"coverage": coverage, "sinr_p5_db": 0.0, "rate_median_bps": 1.0, "spectral_efficiency": 1.0}


def additive(sel):
    return metric(min(1.0, 0.2 * len(sel)))                 # 0.2 per site: five sites reach 0.95


ARGS = dict(spacing=0, finalists=5, seed=42, weights=[1, 1, 1])


def test_with_the_default_budget_the_beam_still_reaches_the_size_that_meets_the_target():
    n = 30
    r = search([(i * 1000.0, 0.0) for i in range(n)], [True] * n, objective="min_sites", min_sites=1, max_sites=12,
               target=0.95, budget=150, preliminary=additive, full=additive, **ARGS)
    best = r["proposals"][0]
    assert best["target_reached"] and len(best["selection"]) == 5
    assert r["evaluations"] <= 150
    assert 5 in r["sizes_evaluated"]


def test_min_sites_stops_growing_at_the_first_feasible_size():
    seen = []

    def evaluate(sel):
        seen.append(sel)
        return additive(sel)

    n = 8
    r = search([(i * 1000.0, 0.0) for i in range(n)], [True] * n, objective="min_sites", min_sites=1, max_sites=8,
               target=0.95, budget=10_000, preliminary=evaluate, full=additive, **ARGS)
    assert r["beam_stopped_because"] == "target met at size 5"
    assert len(r["proposals"][0]["selection"]) == 5


def test_sizes_the_budget_never_reached_are_named():
    n = 30
    r = search([(i * 1000.0, 0.0) for i in range(n)], [True] * n, objective="coverage", min_sites=1, max_sites=12,
               target=0.95, budget=12, preliminary=additive, full=additive, **ARGS)
    assert r["evaluations"] <= 12 and r["budget_exhausted"]
    assert set(r["sizes_evaluated"]) | set(r["sizes_not_evaluated"]) == set(range(1, 13))
    assert not set(r["sizes_evaluated"]) & set(r["sizes_not_evaluated"])


def test_a_small_budget_reserves_room_for_every_size_up_to_max_sites():
    n = 30
    r = search([(i * 1000.0, 0.0) for i in range(n)], [True] * n, objective="coverage", min_sites=1, max_sites=12,
               target=0.95, budget=40, preliminary=additive, full=additive, **ARGS)
    assert r["sizes_not_evaluated"] == [] and max(r["sizes_evaluated"]) == 12


def test_min_sites_sends_the_best_smaller_set_to_the_full_grid_when_the_sample_misjudges_it():
    # the sample says three sites miss (0.94), the full grid says they meet the target (0.96)
    def pre(sel):
        return metric({1: 0.4, 2: 0.7, 3: 0.94}.get(len(sel), 0.97))

    def full(sel):
        return metric({1: 0.4, 2: 0.7, 3: 0.96}.get(len(sel), 0.97))

    n = 6
    r = search([(i * 1000.0, 0.0) for i in range(n)], [True] * n, objective="min_sites", min_sites=1, max_sites=6,
               target=0.95, budget=2000, preliminary=pre, full=full, **ARGS)
    best = r["proposals"][0]
    assert len(best["selection"]) == 3 and best["target_reached"] and best["full"]["coverage"] == 0.96
    assert r["full_evaluations"] <= 5
