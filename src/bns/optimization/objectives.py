"""Deterministic bounded subset search; no assumption that adding a site improves a network.

The evaluator supplies actual network metrics, not a union of individual coverage masks.
A bounded greedy/beam expansion plus seeded random subsets provides the shortlist;
a separate full-grid evaluator ranks it again. No global optimality claim.

Budget: singletons are capped so that every larger size up to max_sites keeps at least
one evaluation; each growth level gets an equal share of what is left (the beam narrows,
and each base tries the best singletons first, when the share is small). Sizes the budget
never reached are listed in `sizes_not_evaluated`. For min_sites the beam stops growing at
the first size (>= min_sites) where a subset meets the target on the sampled grid, and the
best set of that size and of the two sizes below it go to the full grid before ranking (the
sample can misjudge a smaller set). The result is the smallest feasible count found among
the evaluated subsets (heuristic), never a proven minimum.
"""
from __future__ import annotations

from itertools import combinations
from math import hypot
from random import Random

OBJECTIVES = ("coverage", "sinr", "rate", "min_sites", "balanced")
BEAM = 4            # subsets kept per size while growing
NEAR_SIZES = 3      # min_sites: sizes (the smallest meeting the target and those below) whose best set is checked


class Cancelled(RuntimeError):
    pass


def rank(metrics, count, objective, target, max_sites, weights):
    coverage = metrics["coverage"]
    sinr = metrics["sinr_p5_db"] if metrics["sinr_p5_db"] is not None else -1e9
    rate = metrics["rate_median_bps"]
    if objective == "coverage":
        return (-coverage, -sinr, count)
    if objective == "sinr":
        return (-sinr, -coverage, count)
    if objective == "rate":
        return (-rate, -coverage, count)
    if objective == "min_sites":
        return (0, count, -coverage) if coverage >= target else (1, -coverage, count)
    if objective == "balanced":
        quality = metrics["spectral_efficiency"]
        a, b, c = weights
        return (-(a * coverage + b * quality / (1 + quality) + c * (1 - count / max_sites))
                / sum(weights), -coverage, count)
    raise ValueError("Unsupported objective")


def search(points, eligible, *, objective, min_sites, max_sites, spacing, target, budget, finalists,
           seed, weights, preliminary, full, cancelled=lambda: False, progress=lambda n: None,
           required=()):
    """At most budget distinct preliminary and finalists full evaluations; constraints hold at both stages."""
    if objective not in OBJECTIVES:
        raise ValueError("Unsupported objective")
    if not (1 <= min_sites <= max_sites and budget >= 1 and finalists >= 1 and spacing >= 0
            and 0 < target <= 1 and len(weights) == 3 and min(weights) >= 0 and sum(weights) > 0):
        raise ValueError("Invalid search constraints")
    indices = tuple(i for i, ok in enumerate(eligible) if ok)
    conflicts = {i: {j for j in indices if j != i and
                     hypot(points[i][0] - points[j][0], points[i][1] - points[j][1]) < spacing}
                 for i in indices}
    mandatory = tuple(sorted(set(required)))
    if not set(mandatory) <= set(indices) or len(mandatory) > max_sites:
        raise ValueError('Locked stations violate eligibility or station count')
    if any(j in conflicts[i] for i, j in combinations(mandatory, 2)):
        raise ValueError('Locked stations violate minimum spacing')
    optional = tuple(i for i in indices if i not in mandatory and not conflicts[i].intersection(mandatory))
    memo = {}
    rng = Random(seed)

    def check():
        if cancelled():
            raise Cancelled("Optimization cancelled")

    def allowed(sel):
        return all(j not in conflicts[i] for i, j in combinations(sel, 2))

    def order(sel):
        return (*rank(memo[sel], len(sel), objective, target, max_sites, weights), sel)

    def trial(sel):
        check()
        sel = tuple(sorted(set(sel).union(mandatory)))
        if not sel or len(sel) > max_sites or sel in memo or len(memo) >= budget or not allowed(sel):
            return
        memo[sel] = preliminary(sel)
        progress(len(memo))

    def meets(sel):
        return memo[sel]["coverage"] >= target

    # Evaluate singletons in stable order (capped so every larger size keeps room in the budget), then grow
    # promising subsets. Keep paths even if an addition degrades.
    top = min(max_sites, len(mandatory) + len(optional))          # the largest subset that can be formed
    initial_size = len(mandatory) + 1
    levels = max(0, top - initial_size)
    if mandatory:
        trial(mandatory)
    cap = len(optional) if levels == 0 else min(len(optional),
                                                 max(1, min(budget - len(memo) - levels, (budget + 1) // 2)))
    start = len(memo)
    for i in optional:
        if len(memo) >= budget or len(memo) - start >= cap:
            break
        trial((i,))

    def single(i):
        sel = tuple(sorted({i, *mandatory}))
        return (0, order(sel)) if sel in memo else (1, i)
    ranked = sorted(optional, key=single)                         # best singletons first, unevaluated ones last
    beam = sorted((s for s in memo if len(s) == initial_size), key=order)[:BEAM]
    size = initial_size
    while True:
        if objective == "min_sites" and size >= min_sites and any(len(s) == size and meets(s) for s in memo):
            beam_stopped = f"target met at size {size}"
            break
        if size >= top:
            beam_stopped = "max_sites reached" if top == max_sites else "every eligible candidate in the subset"
            break
        if not beam:
            beam_stopped = "no allowed extension"
            break
        if len(memo) >= budget:
            beam_stopped = "budget exhausted"
            break
        share = max(1, (budget - len(memo)) // (top - size))      # an equal share for each level still to grow
        width = min(BEAM, len(beam), max(1, share // max(1, len(optional))))
        start = len(memo)
        for base in beam[:width]:
            for i in ranked:
                if len(memo) >= budget or len(memo) - start >= share:
                    break
                if i not in base:
                    trial((*base, i))
        size += 1
        beam = sorted((s for s in memo if len(s) == size), key=order)[:BEAM]

    # Seeded exploration supplies alternatives even when the greedy path is poor.
    for _ in range(budget * 4):
        check()
        lower = max(0, min_sites - len(mandatory))
        upper = min(max_sites - len(mandatory), len(optional))
        if len(memo) >= budget or upper < lower:
            break
        size = rng.randint(lower, upper)
        trial(rng.sample(optional, size))
    feasible = sorted((s for s in memo if len(s) >= min_sites), key=order)
    shortlist = []
    if objective == "min_sites":
        # the best set of the smallest size meeting the target on the sample and of the sizes just below it: the
        # sampled metrics can miss a smaller set that meets the target on the full grid
        met_sizes = sorted({len(s) for s in feasible if meets(s)})
        if met_sizes:
            best_of = {}
            for s in feasible:
                best_of.setdefault(len(s), s)
            shortlist = [best_of[k] for k in range(met_sizes[0], met_sizes[0] - NEAR_SIZES, -1) if k in best_of]
    shortlist += [s for s in feasible if s not in shortlist]
    results = []
    for sel in shortlist[:finalists]:
        check()
        metrics = full(sel)
        check()
        results.append({"selection": list(sel), "estimated": memo[sel], "full": metrics,
                        "target_reached": metrics["coverage"] >= target,
                        "violations": (["coverage_target"] if objective == "min_sites" and
                                       metrics["coverage"] < target else [])})
    results.sort(key=lambda r: (*rank(r["full"], len(r["selection"]), objective, target, max_sites, weights),
                                r["selection"]))
    for r in results:
        r["objective_order"] = list(rank(r["full"], len(r["selection"]), objective, target, max_sites, weights))
    sizes = sorted({len(s) for s in memo})
    return {"proposals": results, "evaluations": len(memo), "full_evaluations": len(results),
            "eligible": len(indices), "locked": list(mandatory), "budget_exhausted": len(memo) >= budget,
            "sizes_evaluated": sizes,
            "sizes_not_evaluated": [k for k in range(max(1, min_sites, len(mandatory)), top + 1) if k not in sizes],
            "beam_stopped_because": beam_stopped,
            "method": "bounded beam and seeded subset search; no global optimality guarantee"}
