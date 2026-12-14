"""The genetic algorithm over candidate sites (bns.optimization.genetic): a binary chromosome over the candidates,
the first generation seeded with the greedy solution, fitness = sites + a coverage-shortfall penalty, a fixed seed.

Analytical cases: set-cover instances whose optimum is known by enumeration, one where the greedy is not optimal, and
an interference case where adding a site lowers coverage (the function is not monotone). The GA is a heuristic: the
tests check it is never worse than its greedy seed and reproducible, not that it is optimal in general.
"""

from itertools import combinations

import pytest

from bns.optimization import genetic as ga
from bns.optimization.greedy import greedy_sinr_site_selection


def cover(sets, cells):
    """coverage_of(selection) for a union-of-sets problem over `cells` cells."""
    def coverage_of(selection):
        covered = set()
        for i in selection:
            covered |= sets[i]
        return len(covered) / cells
    return coverage_of


# greedy takes the big set first and then needs two more; {1, 2} covers everything with two
TRAP = [{0, 1, 2, 3}, {0, 1, 4}, {2, 3, 5}]


def brute_force(coverage_of, n, target, weight):
    best = None
    for k in range(0, n + 1):
        for sel in combinations(range(n), k):
            f = ga.fitness(len(sel), coverage_of(sel) if sel else 0.0, target, weight)
            if best is None or f < best[0] - 1e-12:
                best = (f, sel)
    return best


def test_fitness_is_sites_plus_the_weighted_shortfall_in_percentage_points():
    assert ga.fitness(3, 0.95, 0.95, 10.0) == 3.0
    assert ga.fitness(3, 0.99, 0.95, 10.0) == 3.0                       # above the target: no bonus
    assert ga.fitness(2, 0.90, 0.95, 10.0) == pytest.approx(2.0 + 10.0 * 5.0)


def test_the_first_generation_contains_the_greedy_solution_and_the_ga_never_does_worse():
    f = cover(TRAP, 6)
    g = greedy_sinr_site_selection(f, 3, 1.0)
    assert g.added == [0, 1, 2]                                          # the greedy additions need all three
    assert g.selected == [1, 2]                                          # its pruning then drops site 0
    r = ga.genetic_site_selection(f, 3, 1.0, seed=7, greedy_selection=g.added)   # seeded with the unpruned path
    assert r.greedy_fitness == 3.0 and r.fitness <= r.greedy_fitness
    assert sorted(r.selected) == [1, 2] and r.fitness == 2.0 and r.coverage == 1.0
    assert r.history[0] <= r.greedy_fitness and r.history == sorted(r.history, reverse=True)


def test_the_same_seed_gives_the_same_result_and_the_seed_is_recorded():
    sets = [{i, (i * 7) % 23, (i * 11) % 23} for i in range(16)]
    f = cover(sets, 23)
    g = greedy_sinr_site_selection(f, 16, 0.9)
    a = ga.genetic_site_selection(f, 16, 0.9, seed=42, greedy_selection=g.selected)
    b = ga.genetic_site_selection(f, 16, 0.9, seed=42, greedy_selection=g.selected)
    assert a == b and a.params["seed"] == 42
    assert a.fitness <= ga.fitness(len(g.selected), g.coverage_after[-1], 0.9, ga.PENALTY_PER_POINT)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_on_small_problems_the_ga_reaches_the_enumerated_optimum(seed):
    sets = [{0, 1, 2}, {2, 3}, {3, 4, 5}, {5, 6}, {6, 7, 0}, {1, 4, 7}, {2, 6}]
    f = cover(sets, 8)
    best, _ = brute_force(f, 7, 1.0, ga.PENALTY_PER_POINT)
    g = greedy_sinr_site_selection(f, 7, 1.0)
    r = ga.genetic_site_selection(f, 7, 1.0, seed=seed, greedy_selection=g.selected)
    assert r.fitness == pytest.approx(best)


def test_a_site_that_lowers_coverage_is_not_kept():
    # site 2 adds interference: with it, coverage falls (the function is not monotone)
    def f(selection):
        s = set(selection)
        base = 0.5 * (0 in s) + 0.45 * (1 in s)
        return base - (0.3 if 2 in s else 0.0)
    r = ga.genetic_site_selection(f, 3, 0.95, seed=5, greedy_selection=[0, 1])
    assert 2 not in r.selected and sorted(r.selected) == [0, 1] and r.coverage == pytest.approx(0.95)


def test_parameters_are_checked_and_an_empty_selection_has_no_coverage():
    f = cover(TRAP, 6)
    with pytest.raises(ValueError):
        ga.genetic_site_selection(f, 0, 0.9)
    with pytest.raises(ValueError):
        ga.genetic_site_selection(f, 3, 1.5)
    with pytest.raises(ValueError):
        ga.genetic_site_selection(f, 3, 0.9, greedy_selection=[5])
    with pytest.raises(ValueError):
        ga.genetic_site_selection(f, 3, 0.9, population=1)
    calls = []
    ga.genetic_site_selection(lambda s: calls.append(s) or 0.0, 3, 0.9, seed=1, generations=2)
    assert () not in calls                                               # never asked for an empty network


def test_the_result_says_it_is_a_heuristic_and_counts_its_work():
    f = cover(TRAP, 6)
    r = ga.genetic_site_selection(f, 3, 1.0, seed=7, greedy_selection=[0, 1, 2])
    assert "no optimality guarantee" in r.method
    assert 0 < r.evaluations <= 2 ** 3 and r.generations >= 1
    assert r.stopped_because in ("generation limit", "no improvement")


def test_threads_give_the_same_result_as_one():
    sets = [{i, (i * 5) % 19, (i * 3) % 19} for i in range(12)]
    f = cover(sets, 19)
    a = ga.genetic_site_selection(f, 12, 0.95, seed=3, workers=1)
    b = ga.genetic_site_selection(f, 12, 0.95, seed=3, workers=4)
    assert a.selected == b.selected and a.fitness == b.fitness and a.history == b.history


def test_among_equal_fitness_the_higher_coverage_wins():
    # one site meets the target either way: site 0 covers 100 %, site 1 covers 96 %
    def f(selection):
        s = set(selection)
        return min(1.0, (1.0 if 0 in s else 0.0) + (0.96 if 1 in s else 0.0))
    r = ga.genetic_site_selection(f, 2, 0.95, seed=1, greedy_selection=[0])
    assert r.selected == [0] and r.coverage == 1.0 and r.fitness == 1.0


def test_the_greedy_seed_is_kept_unless_something_is_strictly_better():
    # sites 0 and 1 each cover everything alone: equal fitness and coverage; the greedy chose 1
    r = ga.genetic_site_selection(lambda s: 1.0, 2, 0.95, seed=1, greedy_selection=[1])
    assert r.selected == [1]


def test_the_population_must_hold_the_tournament_and_the_elite():
    # the smallest population the operators work with comes from the operators themselves
    assert ga.min_population() == max(ga.TOURNAMENT, ga.ELITE + 1) == 3
    assert ga.min_population(tournament=5, elite=1) == 5 and ga.min_population(tournament=2, elite=4) == 5
    f = cover(TRAP, 6)
    with pytest.raises(ga.SettingsError) as e:
        ga.genetic_site_selection(f, 3, 1.0, population=2)
    assert e.value.field == "population" and "at least 3" in str(e.value)
    assert ga.genetic_site_selection(f, 3, 1.0, population=3, seed=1).fitness <= 3.0


@pytest.mark.parametrize("weight", [0.0, -1.0])
def test_a_penalty_of_zero_or_less_is_refused(weight):
    # without a coverage term the fitness rewards removing every site
    with pytest.raises(ga.SettingsError) as e:
        ga.genetic_site_selection(cover(TRAP, 6), 3, 1.0, weight=weight)
    assert e.value.field == "penalty_per_point" and "greater than 0" in str(e.value)


def test_every_setting_is_checked_by_one_function_with_the_field_named():
    ok = {"population": 40, "generations": 60, "patience": 15, "seed": 42, "weight": 10.0}
    ga.check_settings(**ok)
    for field, bad in [("generations", -1), ("patience", 0), ("seed", -3), ("population", 1)]:
        with pytest.raises(ga.SettingsError) as e:
            ga.check_settings(**{**ok, field: bad})
        assert e.value.field == field
    with pytest.raises(ga.SettingsError) as e:
        ga.check_settings(**{**ok, "weight": 0.0})
    assert e.value.field == "penalty_per_point"
