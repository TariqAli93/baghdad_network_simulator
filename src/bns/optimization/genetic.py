"""Genetic algorithm for base-station site selection (specification v2.1 §5.1 step 7, P11).

A chromosome is a binary vector over the candidates (1 = the site transmits). The first generation is seeded with
the greedy solution (bns.optimization.greedy). Fitness, to be minimised, is the number of sites plus a penalty for
the coverage shortfall:

    fitness = sites + w * max(0, target - coverage) * 100        (w per percentage point of shortfall)

Coverage comes from the caller's `coverage_of(selection)`, exactly the function the SINR greedy uses (the network of
the selected sites from cached path gain, every non-serving sector interfering, bns.simulation.network): nothing is
traced and no added site is assumed to help. A fixed seed makes a run reproducible; evaluations are memoised and may
run in threads without changing the result (random draws never depend on the order evaluations finish).

The result is what this heuristic found on these candidates: no optimality guarantee. Elitism keeps the best
chromosome of every generation, and the greedy solution is in the first one, so the result is never worse than the
greedy (by this fitness).

The parameters below are provisional (docs/assumptions.md section 15): algorithm settings, not radio values.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

PENALTY_PER_POINT = 10.0     # sites per percentage point of coverage shortfall
POPULATION = 40
GENERATIONS = 60
PATIENCE = 15                # generations without improvement before stopping
TOURNAMENT = 3
CROSSOVER = 0.9              # probability of a uniform crossover (else a copy of the first parent)
ELITE = 2
SEED = 42
METHOD = "genetic algorithm seeded with the greedy solution: a heuristic, no optimality guarantee"


class SettingsError(ValueError):
    """A setting outside what the algorithm can run with; `field` names it (the API's field name)."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def min_population(tournament: int = TOURNAMENT, elite: int = ELITE) -> int:
    """The smallest population the operators work with: a tournament draws `tournament` entrants from it and at least
    one place must remain after the `elite` copies."""
    return max(int(tournament), int(elite) + 1, 2)


def check_settings(*, population: int = POPULATION, generations: int = GENERATIONS, patience: int = PATIENCE,
                   seed: int = SEED, weight: float = PENALTY_PER_POINT, tournament: int = TOURNAMENT,
                   elite: int = ELITE, crossover: float = CROSSOVER, mutation: float | None = None,
                   workers: int = 1) -> None:
    """Every constraint on the settings, in one place (SettingsError naming the field). The penalty must be positive:
    with no coverage term the fitness (sites only) rewards removing every site."""
    if not 1 <= tournament:
        raise SettingsError("tournament", "The tournament needs at least one entrant.")
    if not 0 <= elite:
        raise SettingsError("elite", "The elite cannot be negative.")
    least = min_population(tournament, elite)
    if population < least:
        raise SettingsError("population", f"The population must be at least {least} (tournament {tournament}, "
                                          f"elite {elite}); {population} was given.")
    if generations < 0:
        raise SettingsError("generations", f"The number of generations cannot be negative; {generations} was given.")
    if patience < 1:
        raise SettingsError("patience", f"The patience must be at least 1 generation; {patience} was given.")
    if seed < 0:
        raise SettingsError("seed", f"The seed must be a non-negative integer; {seed} was given.")
    if not weight > 0:
        raise SettingsError("penalty_per_point", f"The penalty per percentage point must be greater than 0 ({weight} "
                                                 "was given): without a coverage term the fitness rewards removing "
                                                 "every site.")
    if not 0.0 <= crossover <= 1.0:
        raise SettingsError("crossover", "The crossover probability must be between 0 and 1.")
    if mutation is not None and not 0.0 <= mutation <= 1.0:
        raise SettingsError("mutation", "The mutation probability must be between 0 and 1.")
    if workers < 1:
        raise SettingsError("workers", "At least one worker.")


def fitness(sites: int, coverage: float, target: float, weight: float) -> float:
    """Sites plus `weight` per percentage point the coverage falls short of the target (never a bonus above it)."""
    return float(sites) + float(weight) * max(0.0, float(target) - float(coverage)) * 100.0


@dataclass(frozen=True)
class GeneticResult:
    selected: list[int]                 # candidate indices, ascending
    sites: int
    coverage: float
    fitness: float
    target_reached: bool
    greedy_selection: list[int]
    greedy_coverage: float | None
    greedy_fitness: float | None
    generations: int                    # generations run after the first
    evaluations: int                    # distinct selections whose coverage was computed
    history: list[float]                # best fitness of each generation, the first one included
    stopped_because: str                # "generation limit" | "no improvement"
    params: dict = field(default_factory=dict)
    method: str = METHOD


def genetic_site_selection(coverage_of, n_candidates: int, target_fraction: float, *,
                           greedy_selection=None, seed: int = SEED, population: int = POPULATION,
                           generations: int = GENERATIONS, patience: int = PATIENCE, tournament: int = TOURNAMENT,
                           crossover: float = CROSSOVER, mutation: float | None = None, elite: int = ELITE,
                           weight: float = PENALTY_PER_POINT, workers: int = 1) -> GeneticResult:
    """Minimise sites + shortfall penalty over binary selections of `n_candidates` sites (see the module text).
    `coverage_of(selection)` gets a tuple of ascending candidate indices; the empty selection has coverage 0 and is
    never passed to it."""
    n = int(n_candidates)
    if n <= 0:
        raise ValueError("There are no candidates.")
    if not 0.0 <= target_fraction <= 1.0:
        raise ValueError("target_fraction must be between 0 and 1.")
    check_settings(population=population, generations=generations, patience=patience, seed=seed, weight=weight,
                   tournament=tournament, elite=elite, crossover=crossover, mutation=mutation, workers=workers)
    greedy = sorted({int(i) for i in (greedy_selection or [])})
    if any(not 0 <= i < n for i in greedy):
        raise ValueError("The greedy selection names a candidate that does not exist.")
    mutation = 1.0 / n if mutation is None else float(mutation)
    rng = np.random.default_rng(seed)
    memo: dict[bytes, float] = {}
    computed = [0]                       # coverage_of calls (the empty selection is never computed)

    def key(c: np.ndarray) -> bytes:
        return np.packbits(c).tobytes()

    def coverage(c: np.ndarray) -> float:
        return memo[key(c)]

    def evaluate(pop: list[np.ndarray], pool) -> None:
        todo, seen = [], set()
        for c in pop:
            k = key(c)
            if k not in memo and k not in seen:
                seen.add(k)
                todo.append(c)
        sel = [tuple(int(i) for i in np.flatnonzero(c)) for c in todo]
        nonempty = [s for s in sel if s]
        values = list(pool.map(coverage_of, nonempty)) if pool is not None else [coverage_of(s) for s in nonempty]
        computed[0] += len(nonempty)
        it = iter(values)
        for c, s in zip(todo, sel, strict=True):
            memo[key(c)] = float(next(it)) if s else 0.0

    def fit(c: np.ndarray) -> float:
        return fitness(int(c.sum()), coverage(c), target_fraction, weight)

    seed_key = None

    def order(c: np.ndarray):
        # fitness, then the higher coverage, then the greedy seed itself (kept unless something is strictly
        # better), then the bit string: ties are broken the same way in every run
        return fit(c), -coverage(c), key(c) != seed_key, tuple(int(b) for b in c)

    def ranked(pop: list[np.ndarray]) -> list[np.ndarray]:
        return sorted(pop, key=order)

    # first generation: the greedy solution, then random selections of about its size
    first: list[np.ndarray] = []
    if greedy:
        g = np.zeros(n, dtype=bool)
        g[greedy] = True
        first.append(g)
        seed_key = key(g)
    density = min(max(len(greedy) / n, 1.0 / n), 0.5) if greedy else 0.5
    while len(first) < population:
        c = rng.random(n) < density
        if not c.any():
            c[int(rng.integers(n))] = True
        first.append(c)

    pool = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        evaluate(first, pool)
        pop = ranked(first)
        history = [fit(pop[0])]
        stale, run, stopped = 0, 0, "generation limit"
        for _ in range(generations):
            run += 1
            scores = [order(c) for c in pop]
            children = [c.copy() for c in pop[:elite]]
            while len(children) < population:
                parents = []
                for _ in range(2):
                    entrants = rng.integers(len(pop), size=tournament)
                    parents.append(pop[int(min(entrants, key=lambda i: (scores[i], i)))])
                if rng.random() < crossover:
                    mask = rng.random(n) < 0.5
                    child = np.where(mask, parents[0], parents[1])
                else:
                    child = parents[0].copy()
                child = child ^ (rng.random(n) < mutation)
                children.append(child)
            evaluate(children, pool)
            pop = ranked(children)
            best = fit(pop[0])
            if best < history[-1] - 1e-12:
                stale = 0
            else:
                stale += 1
            history.append(min(best, history[-1]))
            if stale >= patience:
                stopped = "no improvement"
                break
    finally:
        if pool is not None:
            pool.shutdown()

    best = pop[0]
    selected = [int(i) for i in np.flatnonzero(best)]
    cov = coverage(best)
    greedy_cov = greedy_fit = None
    if greedy:
        g = np.zeros(n, dtype=bool)
        g[greedy] = True
        greedy_cov, greedy_fit = coverage(g), fit(g)
    params = {"seed": seed, "population": population, "generations": generations, "patience": patience,
              "tournament": tournament, "crossover": crossover, "mutation": mutation, "elite": elite,
              "penalty_per_point": weight, "target": target_fraction}
    return GeneticResult(selected, len(selected), cov, fit(best), cov >= target_fraction, greedy, greedy_cov,
                         greedy_fit, run, computed[0], history, stopped, params)
