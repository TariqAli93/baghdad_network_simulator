"""The genetic algorithm's returned selection and its comparison with the greedy are lexicographic: meeting the
target first, then fewer sites, then higher coverage (when nothing meets the target: higher coverage, then fewer
sites). The soft-penalty fitness still drives the evolution. Analytical coverage functions."""

import pytest

from bns.optimization import genetic as ga


def by_size(values):
    """Coverage depends on the number of sites only."""
    return lambda selection: values.get(len(selection), 0.0)


def test_a_feasible_greedy_seed_is_not_replaced_by_a_smaller_set_that_misses_the_target():
    # four sites meet 0.95 (0.951); three sites miss it by 0.05 points: lower penalised fitness (3.5 < 4)
    cov = by_size({1: 0.3, 2: 0.6, 3: 0.9495, 4: 0.951, 5: 0.96, 6: 0.97, 7: 0.98, 8: 0.99})
    r = ga.genetic_site_selection(cov, 8, 0.95, greedy_selection=[0, 1, 2, 3], seed=1)
    assert r.target_reached and r.sites == 4 and r.coverage == pytest.approx(0.951)
    assert r.lowest_fitness <= r.fitness                                   # the evolution's own best is recorded
    assert not ga.better(4, 0.951, r.sites, r.coverage, 0.95)


def test_better_is_lexicographic():
    t = 0.95
    assert ga.better(4, 0.96, 3, 0.95, t)                 # both feasible, fewer sites
    assert ga.better(4, 0.96, 4, 0.97, t)                 # equal sites, higher coverage
    assert not ga.better(4, 0.96, 4, 0.96, t)             # same: not better
    assert not ga.better(4, 0.96, 3, 0.94, t)             # smaller but misses the target
    assert ga.better(4, 0.90, 6, 0.95, t)                 # the greedy missed, the GA meets it
    assert ga.better(4, 0.90, 6, 0.92, t)                 # both miss: higher coverage
    assert not ga.better(4, 0.90, 3, 0.90, t)             # both miss, equal coverage: not called better
    assert ga.selection_order(3, 0.96, t) < ga.selection_order(2, 0.94, t)


def test_a_zero_target_needs_no_site():
    r = ga.genetic_site_selection(lambda s: 1.0, 3, 0.0, seed=1)
    assert r.selected == [] and r.sites == 0 and r.target_reached


def test_a_negative_target_is_refused():
    with pytest.raises(ValueError):
        ga.genetic_site_selection(lambda s: 1.0, 3, -0.1, seed=1)
