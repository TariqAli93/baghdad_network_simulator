/**
 * Reading a recorded site plan (GET /api/v1/planning/plans) for display: candidate roofs from the run's
 * candidates.geojson, the coverage curve of the greedy selection, and the additions that would have lowered
 * coverage. Values are the run's own; nothing is re-evaluated here.
 */
import type { PlanBand, SitePlan, SitePlanRow } from '@/api/generated/model'
import { ApiError } from '@/api/http'

export interface CandidateRoof {
  id: string
  lon: number
  lat: number
  buildingId: string | null
  antennaHeightM: number | null
  roofHeightM: number | null
  roofCategory: string | null
}

type Obj = Record<string, unknown>
const obj = (v: unknown): Obj | null => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null)
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const str = (v: unknown): string | null => (typeof v === 'string' && v ? v : null)

/** the stations an objective search refused and why (its error's details.excluded: rooftop_rule, no_enabled_carrier,
 * power_limit); empty for any other failure */
export function excludedStations(e: unknown): { station: string; reasons: string[] }[] {
  const list = e instanceof ApiError ? e.details.excluded : null
  if (!Array.isArray(list)) return []
  const rows = list.map(obj).filter((x): x is Obj => !!x && typeof x.station === 'string' && Array.isArray(x.reasons))
  return rows.length === list.length ? rows.map((x) => ({ station: x.station as string, reasons: (x.reasons as unknown[]).map(String) })) : []
}

/** a failed objective search or candidate preparation in words: the text (studio.objective.fail.<key>), the stage
 * where it is fixed (simulate: the stations' traces; stations: the stations), the stations it excluded with their
 * reasons (studio.objective.reason.*) and the server's own text where only it says what was wrong */
export interface PlannerFailure {
  key: string
  values: Record<string, unknown>
  action: 'simulate' | 'stations' | null
  excluded: { station: string; reasons: string[] }[]
  detail: string | null
}

const PLANNER_CODES: Record<string, { key: string; action?: PlannerFailure['action']; detail?: boolean }> = {
  no_eligible_candidates: { key: 'noEligible' },
  locked_station_constraints: { key: 'locked' },
  unknown_locked_station: { key: 'lockedInvalid' },
  locked_station_disabled: { key: 'lockedInvalid' },
  plan_unavailable: { key: 'unavailable', action: 'stations' },
  candidate_limit: { key: 'tooMany', action: 'stations' },
  planning_busy: { key: 'busy' },
  planning_cancelled: { key: 'cancelled' },
  invalid_planning_constraints: { key: 'constraints', detail: true },
  invalid_constraints: { key: 'constraints', detail: true },
}

export function plannerFailure(e: unknown): PlannerFailure {
  const out = (key: string, values: Record<string, unknown> = {}, action: PlannerFailure['action'] = null, detail: string | null = null): PlannerFailure =>
    ({ key, values, action, excluded: excludedStations(e), detail })
  if (!(e instanceof ApiError)) return out('other', {}, null, String((e as { message?: unknown } | null)?.message ?? e))
  if (e.offline) return out('offline')
  if (e.code === 'traces_missing') {
    const missing = num(e.details.missing)
    const jobs = num(e.details.jobs)
    return missing !== null && jobs !== null ? out('traces', { missing, jobs }, 'simulate') : out('tracesAny', {}, 'simulate')
  }
  const known = PLANNER_CODES[e.code]
  if (!known) return out('other', {}, null, e.message)
  const excluded = excludedStations(e)
  return out(known.key, { n: excluded.length }, known.action ?? null, known.detail ? e.message : null)
}

/** the settings an objective search needs that are not set (studio.objective.need.<key>), in the form's order */
export function plannerMissing(v: { project: boolean; design: boolean; spacing: number | null; target: number | null; minSites: number; maxSites: number }): string[] {
  const out: string[] = []
  if (!v.project) out.push('project')
  if (!v.design) out.push('design')
  if (num(v.spacing) === null || (v.spacing as number) < 0) out.push('spacing')
  if (num(v.target) === null || (v.target as number) <= 0 || (v.target as number) > 1) out.push('target')
  if (num(v.minSites) === null || num(v.maxSites) === null || v.minSites < 1 || v.maxSites < v.minSites) out.push('sites')
  return out
}

/** candidate roofs of a plan (a GeoJSON FeatureCollection of points); malformed features are skipped */
export function candidateRoofs(fc: unknown): CandidateRoof[] {
  const features = obj(fc)?.features
  if (!Array.isArray(features)) return []
  return features.flatMap((f) => {
    const g = obj(obj(f)?.geometry)
    const p = obj(obj(f)?.properties) ?? {}
    const c = g?.coordinates
    const id = str(p.site_id)
    if (g?.type !== 'Point' || !Array.isArray(c) || num(c[0]) === null || num(c[1]) === null || !id) return []
    return [{ id, lon: c[0] as number, lat: c[1] as number, buildingId: str(p.building_id), antennaHeightM: num(p.antenna_height_m), roofHeightM: num(p.roof_height_m), roofCategory: str(p.roof_height_category) }]
  })
}

/**
 * Coverage (%) against the number of selected sites: the recorded coverage before the first choice (when the
 * history has it), then the coverage after each choice.
 */
export function coverageCurve(band: Pick<PlanBand, 'coverage_after' | 'steps'>): [number, number][] {
  const out: [number, number][] = []
  const before = band.steps[0]?.coverage_before
  if (typeof before === 'number' && Number.isFinite(before)) out.push([0, before * 100])
  band.coverage_after.forEach((c, i) => out.push([i + 1, c * 100]))
  return out
}

export interface Degrading {
  step: number | null
  candidate: string
  change: number | null
}

/** evaluated additions that would have lowered coverage (recorded by the greedy; never selected) */
export function degradingAdditions(band: Pick<PlanBand, 'degrading_additions'>): Degrading[] {
  return band.degrading_additions.flatMap((d) => {
    const o = obj(d)
    if (!o) return []
    return [{ step: num(o.step), candidate: str(o.candidate) ?? String(o.candidate ?? '—'), change: num(o.change) }]
  })
}

/** the selected sites of a band in selection order, with their roof when the plan recorded it */
export function selectedSites(band: Pick<PlanBand, 'selected'>, roofs: CandidateRoof[]): { order: number; id: string; roof: CandidateRoof | null }[] {
  const byId = new Map(roofs.map((r) => [r.id, r]))
  return band.selected.map((id, i) => ({ order: i + 1, id, roof: byId.get(id) ?? null }))
}

/** SINR threshold, interference load and overrides of a plan, as its summary rows recorded them */
export function planCriterion(plan: Pick<SitePlan, 'run_id'>, rows: SitePlanRow[]): { thresholdDb: number | null; load: number | null; overrides: boolean } | null {
  const r = rows.find((x) => x.run === plan.run_id)
  return r ? { thresholdDb: r.threshold_db, load: r.load, overrides: r.overrides } : null
}

/** the x-axis extent of the curve chart: at least one site */
export function maxSites(bands: Pick<PlanBand, 'coverage_after'>[]): number {
  return Math.max(1, ...bands.map((b) => b.coverage_after.length))
}
