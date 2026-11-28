/**
 * Display helpers of Network Planning beyond the recorded plan itself: the selection history grouped by step, the
 * "sites vs frequency" series, the state of a re-evaluation form and of the automatic planning of a design. Values
 * come from the backend (bns.app.planning, bns.app.evidence); nothing is computed here.
 */
import type { AutoPlan, AutoPlanStatus, FrequencySeries, HistoryRow, ReevaluationDefaults } from '@/api/generated/model'

export interface HistoryStep {
  step: number
  before: number
  chosen: string | null
  candidates: { candidate: string; coverage: number; change: number; selected: boolean }[]
}

/** selection_history.csv rows of one band as steps: every candidate evaluated, best first, the chosen one marked. */
export function historySteps(rows: HistoryRow[], scenario: string): HistoryStep[] {
  const by = new Map<number, HistoryStep>()
  for (const r of rows) {
    if (r.scenario !== scenario) continue
    const s = by.get(r.step) ?? { step: r.step, before: r.coverage_before, chosen: null, candidates: [] }
    s.candidates.push({ candidate: r.candidate, coverage: r.coverage_if_added, change: r.change, selected: r.selected })
    if (r.selected) s.chosen = r.candidate
    by.set(r.step, s)
  }
  const steps = [...by.values()].sort((a, b) => a.step - b.step)
  for (const s of steps) s.candidates.sort((a, b) => b.coverage - a.coverage || a.candidate.localeCompare(b.candidate))
  return steps
}

/** The case a series stands for: threshold, load and dataset variant as recorded. */
export function seriesCase(s: Pick<FrequencySeries, 'threshold_db' | 'load' | 'variant'>): { threshold: string; load: string; variant: string } {
  const n = (v: number | null | undefined) => (v == null ? '—' : String(v).replace('-', '−'))
  return { threshold: n(s.threshold_db), load: n(s.load), variant: s.variant ?? '—' }
}

/** [frequency GHz, sites] points of a series in frequency order (the backend sorts them; kept stable here). */
export function seriesPoints(s: Pick<FrequencySeries, 'points'>): [number, number][] {
  return [...s.points].sort((a, b) => a.frequency_ghz - b.frequency_ghz).map((p) => [p.frequency_ghz, p.sites])
}

export interface ReevaluationForm {
  sites: string[]
  interference_activity: number
  coverage_threshold: number
  target: number
}

/** A form that starts from exactly the recorded values (bns.app.planning.defaults). */
export function formFromDefaults(d: ReevaluationDefaults): ReevaluationForm {
  return { sites: [...d.selected], interference_activity: d.interference_activity, coverage_threshold: d.coverage_threshold, target: d.target }
}

/** Which recorded values the form changes (the backend labels such a re-evaluation a sensitivity case). */
export function changedValues(d: ReevaluationDefaults, f: ReevaluationForm): ('interference_activity' | 'coverage_threshold' | 'target' | 'sites')[] {
  const out: ('interference_activity' | 'coverage_threshold' | 'target' | 'sites')[] = []
  if (f.interference_activity !== d.interference_activity) out.push('interference_activity')
  if (f.coverage_threshold !== d.coverage_threshold) out.push('coverage_threshold')
  if (f.target !== d.target) out.push('target')
  if ([...f.sites].sort().join() !== [...d.selected].sort().join()) out.push('sites')
  return out
}

/** The value is inside the core's technical range (bns.simulation.experiment.RADIO_OVERRIDES via the backend). */
export function inRange(value: number, range: number[] | undefined): boolean {
  return Number.isFinite(value) && (!range || range.length < 2 || (value >= range[0]! && value <= range[1]!))
}

export type AutoPlanState = 'loading' | 'error' | 'unavailable' | 'missing' | 'ready' | 'planned'

/** What the automatic-planning panel can offer: nothing without two transmitters, a refusal while traces are missing
 * (no tracing from here), else the greedy and its result. */
export function autoPlanState(status: AutoPlanStatus | null | undefined, plan: AutoPlan | null | undefined, error: unknown): AutoPlanState {
  if (error) return 'error'
  if (!status) return 'loading'
  if (!status.available) return 'unavailable'
  if (!status.complete) return 'missing'
  return plan && plan.carrier_id === status.carrier ? 'planned' : 'ready'
}

/** The plan to keep, as the Studio stores it: the carrier, the selected stations and the design's stations with
 * exactly those switched on (bns.app.planning.keep_plan on the server). */
export interface KeptPlan {
  carrier: string
  selected: string[]
  target: number
  coverage: number | null
  targetReached: boolean
  stations: Record<string, unknown>[]
}

export function keptPlan(plan: AutoPlan): KeptPlan {
  return {
    carrier: plan.carrier_id,
    selected: [...plan.selected],
    target: plan.target,
    coverage: plan.coverage_after.at(-1) ?? null,
    targetReached: plan.target_reached,
    stations: plan.kept_stations.map((s) => ({ ...s })),
  }
}
