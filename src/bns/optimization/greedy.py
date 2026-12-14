"""Greedy base-station site selection.

Coverage masks (greedy_site_selection): at each step the candidate that newly covers the
most cells is added, until the coverage target is met or no candidate adds anything.
Whole-network SINR (greedy_sinr_site_selection): additions by network coverage, then a
backward elimination of sites that later additions made redundant. Either result is the
smallest feasible count found among the evaluated candidates by a heuristic, never a
proven minimum.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class GreedyResult:
    selected: list[int]             # candidate indices in the order they were chosen
    coverage_after: list[float]     # covered share after each choice
    gain: list[float]               # share newly covered by each choice
    target_reached: bool
    uncovered_cells: np.ndarray     # indices of cells still uncovered at the end


def greedy_site_selection(covered, target_fraction: float,
                          max_sites: int | None = None) -> GreedyResult:
    """Select sites from a boolean table covered[site, cell].

    Ties are broken by the lowest candidate index, so the same input always
    gives the same answer. Candidates that would add no coverage are never
    selected; an unreachable target is reported through `target_reached`.
    A target of 0 needs no site (empty selection).
    """
    covered = np.asarray(covered)
    if covered.dtype != bool or covered.ndim != 2:
        raise ValueError("covered must be a boolean array of shape [sites, cells].")
    n_sites, n_cells = covered.shape
    if n_cells == 0:
        raise ValueError("There are no cells to cover.")
    if not 0.0 <= target_fraction <= 1.0:
        raise ValueError("target_fraction must be between 0 and 1.")

    is_covered = np.zeros(n_cells, dtype=bool)
    selected, coverage_after, gain = [], [], []
    limit = n_sites if max_sites is None else min(max_sites, n_sites)
    while is_covered.mean() < target_fraction and len(selected) < limit:
        new_cells = (covered & ~is_covered).sum(axis=1)
        best = int(np.argmax(new_cells))        # argmax returns the lowest index on ties
        if new_cells[best] == 0:
            break
        is_covered |= covered[best]
        selected.append(best)
        gain.append(float(new_cells[best] / n_cells))
        coverage_after.append(float(is_covered.mean()))
    return GreedyResult(selected, coverage_after, gain,
                        bool(is_covered.mean() >= target_fraction),
                        np.flatnonzero(~is_covered))


@dataclass(frozen=True)
class SinrGreedyResult:
    selected: list[int]             # the reported selection (after pruning), in the order the sites were added
    coverage_after: list[float]     # SINR coverage of the whole network of selected[:k], k = 1..len(selected)
    evaluations: list[dict]         # per addition step: coverage the selection would have with each candidate
    degrading_additions: list[dict]  # evaluated additions that would have LOWERED coverage
    target_reached: bool
    stopped_because: str            # why the additions stopped: target reached / site limit / candidates exhausted
    # fields below were added later; their defaults keep older constructions readable
    added: list[int] = field(default_factory=list)              # every addition of the greedy path, in order
    coverage_added: list[float] = field(default_factory=list)   # network coverage after each addition of the path
    reported_prefix: int = 0        # additions kept before pruning: the shortest prefix meeting the target, else
                                    # the prefix with the highest coverage (ties: the shorter one)
    stalls: list[dict] = field(default_factory=list)            # steps at which no candidate raised coverage and the
                                                                # best one was still added: {step, candidate, change}
    pruned: list[dict] = field(default_factory=list)            # backward elimination after the target was met:
                                                                # {candidate, coverage_after_removal, coverage_without}
    evaluation_count: int = 0       # distinct selections whose coverage was computed (additions and pruning)


def greedy_sinr_site_selection(coverage_of, n_candidates: int, target_fraction: float,
                               max_sites: int | None = None) -> SinrGreedyResult:
    """Greedy selection on the coverage of the WHOLE network, interference included, then backward elimination.

    coverage_of(selection) must return the covered share of outdoor cells when
    exactly the sites in `selection` (a tuple of candidate indices) transmit, with
    every selected sector interfering (bns.simulation.network). Unlike
    greedy_site_selection this is not a union of coverage masks: a candidate that
    adds more interference than service lowers coverage, and such additions are
    reported in `degrading_additions`.

    Additions: at each step the candidate giving the highest network coverage is
    added (ties: lowest index), also when no candidate raises coverage (a local
    stall, recorded in `stalls`; several additions together may still reach the
    target). The additions stop when the target is met or at the site limit
    (`max_sites`, else every candidate). The reported prefix is the shortest prefix
    of the additions that met the target, else the one with the highest coverage.
    Pruning (only when the target was met): repeatedly remove the site whose removal
    keeps coverage at or above the target and leaves the highest coverage (ties:
    lowest index), until no removal keeps the target. Every distinct selection is
    computed once: at most n_candidates x additions evaluations for the additions,
    k(k+1)/2 more for the pruning of k sites.

    A target of 0 needs no site (empty selection), as in greedy_site_selection.
    The result is the smallest feasible count this heuristic found among these
    candidates, never a proven minimum.
    """
    if n_candidates <= 0:
        raise ValueError("There are no candidates.")
    if not 0.0 <= target_fraction <= 1.0:
        raise ValueError("target_fraction must be between 0 and 1.")
    if target_fraction <= 0.0:
        return SinrGreedyResult([], [], [], [], True, "target reached")
    memo: dict[tuple[int, ...], float] = {}

    def coverage(selection: list[int]) -> float:
        key = tuple(sorted(selection))
        if key not in memo:
            memo[key] = float(coverage_of(tuple(selection)))
        return memo[key]

    limit = n_candidates if max_sites is None else min(max_sites, n_candidates)
    added: list[int] = []
    coverage_added: list[float] = []
    evaluations: list[dict] = []
    degrading: list[dict] = []
    stalls: list[dict] = []
    current = 0.0
    while True:
        if added and current >= target_fraction:
            stopped = "target reached"
            break
        if len(added) >= limit:
            stopped = "site limit reached" if len(added) < n_candidates else "candidates exhausted"
            break
        trial = {c: coverage(added + [c]) for c in range(n_candidates) if c not in added}
        evaluations.append({"step": len(added) + 1, "before": current, "coverage_with": trial})
        if added:
            degrading += [{"step": len(added) + 1, "candidate": c, "change": v - current}
                          for c, v in trial.items() if v < current]
        best = min(trial, key=lambda c: (-trial[c], c))
        if added and trial[best] <= current:
            stalls.append({"step": len(added) + 1, "candidate": best, "change": trial[best] - current})
        added.append(best)
        current = trial[best]
        coverage_added.append(current)

    met = [k for k, v in enumerate(coverage_added) if v >= target_fraction]
    prefix = met[0] + 1 if met else int(np.argmax(coverage_added)) + 1    # argmax: the shorter prefix on ties
    selected = added[:prefix]
    pruned: list[dict] = []
    if met:
        while len(selected) > 1:
            without = {s: coverage([x for x in selected if x != s]) for s in selected}
            keeps = {s: v for s, v in without.items() if v >= target_fraction}
            if not keeps:
                break
            drop = min(keeps, key=lambda s: (-keeps[s], s))
            selected = [x for x in selected if x != drop]
            pruned.append({"candidate": drop, "coverage_after_removal": keeps[drop], "coverage_without": without})
    coverage_after = ([coverage(selected[:k]) for k in range(1, len(selected) + 1)] if pruned
                      else coverage_added[:prefix])
    reached = bool(selected) and coverage_after[-1] >= target_fraction
    return SinrGreedyResult(selected, coverage_after, evaluations, degrading, reached, stopped,
                            added, coverage_added, prefix, stalls, pruned, len(memo))
