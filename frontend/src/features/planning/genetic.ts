/**
 * The genetic algorithm seeded with the greedy (bns.optimization.genetic, POST /planning/genetic and
 * /planning/auto/genetic): both arms on the same candidates, the convergence by generation and the settings. Both are
 * heuristics with no optimality guarantee; the genetic algorithm keeps its greedy seed unless it finds a lower fitness.
 */
import type { AutoGenetic, GaArm, GeneticComparison } from '@/api/generated/model'

export interface GaSettings {
  seed: number
  population: number
  generations: number
  patience: number
  penalty_per_point: number
}

/** the module's provisional defaults (docs/assumptions.md section 15) */
export const GA_DEFAULTS: GaSettings = { seed: 42, population: 40, generations: 60, patience: 15, penalty_per_point: 10 }

/**
 * A form check before sending, mirroring the backend: the lower bounds are the core's own constraints
 * (bns.optimization.genetic.check_settings: population at least max(tournament 3, elite 2 + 1) = 3, patience at least
 * 1, penalty greater than 0 because without a coverage term the fitness rewards removing every site), the upper
 * bounds the studio's caps on one request (GA_CAPS). The backend decides: anything else answers 422 with the core's
 * message.
 */
export const GA_LIMITS: Record<keyof GaSettings, [number, number]> = {
  seed: [0, 2 ** 32 - 1],
  population: [3, 400],
  generations: [0, 1000],
  patience: [1, 1000],
  penalty_per_point: [0, 1e6],
}

/** the penalty's lower bound is exclusive */
export function gaFieldValid(k: keyof GaSettings, v: unknown): boolean {
  const [lo, hi] = GA_LIMITS[k]
  if (typeof v !== 'number' || !Number.isFinite(v) || v > hi) return false
  return k === 'penalty_per_point' ? v > lo : Number.isInteger(v) && v >= lo
}

export function gaSettingsValid(s: GaSettings): boolean {
  return (Object.keys(GA_LIMITS) as (keyof GaSettings)[]).every((k) => gaFieldValid(k, s[k]))
}

export function gaRequest(s: GaSettings): GaSettings {
  return { seed: s.seed, population: s.population, generations: s.generations, patience: s.patience, penalty_per_point: s.penalty_per_point }
}

export interface GaRow {
  arm: 'greedy' | 'genetic'
  sites: number
  coverage: number
  fitness: number
  generations: number | null
  evaluations: number | null
  seconds: number | null
  selected: string[]
}

export function gaRows(c: Pick<GeneticComparison | AutoGenetic, 'greedy' | 'genetic'>): GaRow[] {
  const row = (arm: GaRow['arm'], a: GaArm): GaRow => ({
    arm,
    sites: a.sites,
    coverage: a.coverage,
    fitness: a.fitness,
    generations: a.generations ?? null,
    evaluations: a.evaluations ?? null,
    seconds: a.seconds ?? null,
    selected: a.selected,
  })
  return [row('greedy', c.greedy), row('genetic', c.genetic)]
}

/** better: a lower fitness than the greedy seed; same: the seed kept; worse would be a defect (the seed is elite) */
export function gaVerdict(c: Pick<GeneticComparison | AutoGenetic, 'greedy' | 'genetic'>): 'better' | 'same' | 'worse' {
  const d = c.genetic.fitness - c.greedy.fitness
  return d < -1e-12 ? 'better' : d > 1e-12 ? 'worse' : 'same'
}

/** the best fitness after each generation, generation 0 being the seeded first generation */
export function convergence(a: Pick<GaArm, 'history'>): [number, number][] {
  return (a.history ?? []).map((f, i) => [i, f])
}
