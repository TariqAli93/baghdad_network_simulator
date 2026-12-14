"""SINR greedy: backward elimination after the target is met, continuing past local stalls, and a zero target.

Analytical cases on hand-built coverage functions (union of cell sets, or explicit tables with interference).
The greedy is a heuristic: the tests check the documented rules, never that a count is minimal.
"""

import pytest

from bns.optimization.greedy import greedy_sinr_site_selection


def cover(sets, cells):
    def coverage_of(selection):
        covered = set()
        for i in selection:
            covered |= sets[i]
        return len(covered) / cells
    return coverage_of


def table(values):
    return lambda selection: values[tuple(sorted(selection))]


# site 0 is the largest set but redundant once 1 and 2 are both in: {1, 2} covers all ten cells
REDUNDANT_FIRST = [{0, 1, 2, 3, 4, 5}, {0, 1, 2, 6, 7}, {3, 4, 5, 8, 9}]


def test_a_site_made_redundant_by_later_additions_is_removed_after_the_target_is_met():
    r = greedy_sinr_site_selection(cover(REDUNDANT_FIRST, 10), 3, 1.0)
    assert r.added == [0, 1, 2] and r.coverage_added == pytest.approx([0.6, 0.8, 1.0])
    assert r.selected == [1, 2] and r.coverage_after == pytest.approx([0.5, 1.0])
    assert r.target_reached and r.stopped_because == "target reached"
    assert [p["candidate"] for p in r.pruned] == [0]
    assert r.pruned[0]["coverage_after_removal"] == pytest.approx(1.0)
    assert r.pruned[0]["coverage_without"] == pytest.approx({0: 1.0, 1: 0.8, 2: 0.8})


def test_pruning_removes_the_site_leaving_the_highest_coverage_and_breaks_ties_by_the_lowest_index():
    # after 0, 1, 2, 3 (target 0.9 met at 0.95): without 0 -> 0.92, without 1 -> 0.92 (a tie), without 2 or 3
    # the target is missed; afterwards no further removal keeps it
    values = {(0,): 0.6, (1,): 0.5, (2,): 0.4, (3,): 0.3, (0, 1): 0.7, (0, 2): 0.65, (0, 3): 0.62,
              (0, 1, 2): 0.8, (0, 1, 3): 0.75, (0, 1, 2, 3): 0.95, (1, 2, 3): 0.92, (0, 2, 3): 0.92}
    r = greedy_sinr_site_selection(lambda s: values.get(tuple(sorted(s)), 0.5), 4, 0.9)
    assert r.added == [0, 1, 2, 3]
    assert [p["candidate"] for p in r.pruned] == [0] and r.selected == [1, 2, 3]
    assert r.coverage_after == pytest.approx([0.5, 0.5, 0.92]) and r.target_reached


def test_nothing_is_pruned_when_every_removal_would_miss_the_target():
    cov = table({(0,): 0.5, (1,): 0.6, (2,): 0.2, (0, 1): 0.7, (1, 2): 0.9, (0, 2): 0.6, (0, 1, 2): 0.95})
    r = greedy_sinr_site_selection(cov, 3, 0.85)
    assert r.selected == [1, 2] and r.coverage_after == [0.6, 0.9] and r.pruned == []


def test_the_greedy_continues_past_a_stall_and_reports_the_shortest_prefix_that_met_the_target():
    # after site 0 no single addition raises coverage (interference), but adding 1 then 2 reaches the target
    cov = table({(0,): 0.6, (1,): 0.3, (2,): 0.3, (0, 1): 0.55, (0, 2): 0.5, (1, 2): 0.7, (0, 1, 2): 0.96})
    r = greedy_sinr_site_selection(cov, 3, 0.95)
    assert r.added == [0, 1, 2] and r.coverage_added == pytest.approx([0.6, 0.55, 0.96])
    assert r.stalls == [{"step": 2, "candidate": 1, "change": pytest.approx(-0.05)}]
    assert r.target_reached and r.stopped_because == "target reached"
    assert r.selected == [0, 1, 2] and r.coverage_after[-1] == pytest.approx(0.96)


def test_when_the_target_is_never_met_the_best_coverage_prefix_is_reported():
    cov = table({(0,): 0.6, (1,): 0.1, (2,): 0.3, (0, 1): 0.65, (0, 2): 0.5, (0, 1, 2): 0.55})
    r = greedy_sinr_site_selection(cov, 3, 0.95)
    assert r.added == [0, 1, 2]
    assert r.selected == [0, 1] and r.coverage_after == pytest.approx([0.6, 0.65])
    assert not r.target_reached and r.stopped_because == "candidates exhausted" and r.pruned == []
    assert r.reported_prefix == 2


def test_the_number_of_evaluations_stays_bounded_by_candidates_times_steps():
    calls = []

    def cov(selection):
        calls.append(tuple(sorted(selection)))
        return 0.1 * len(selection) - 0.01 * len(selection) ** 2      # never reaches 0.95

    n = 8
    r = greedy_sinr_site_selection(cov, n, 0.95, max_sites=5)
    assert len(r.added) == 5 and r.stopped_because == "site limit reached" and not r.target_reached
    assert len(set(calls)) == len(calls)                                # memoised: no set computed twice
    assert len(calls) <= n * 5
    assert r.evaluation_count == len(calls)


def test_a_zero_target_needs_no_site_and_a_negative_or_too_large_target_is_refused():
    r = greedy_sinr_site_selection(lambda s: 1.0, 3, 0.0)
    assert r.selected == [] and r.target_reached and r.stopped_because == "target reached"
    for bad in (-0.1, 1.2):
        with pytest.raises(ValueError):
            greedy_sinr_site_selection(lambda s: 1.0, 3, bad)
