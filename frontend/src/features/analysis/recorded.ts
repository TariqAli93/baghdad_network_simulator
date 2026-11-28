/**
 * Chart data of the recorded analyses (Analysis › Comparison › recorded): the TR 38.901 RMSE per band, the
 * threshold × load sensitivity curves and their reference thresholds. The numbers are the records' own (the reference
 * threshold comes from the record, never a fixed −10 dB line).
 */

export interface RmseRow {
  model: string
  scenario_id: string
  class: string
  rmse_db: number | null
}

/** RMSE per band for one model and LOS class, in the given band order (null where the record has none). */
export function rmseSeries(rows: RmseRow[], model: string, cls: 'LOS' | 'NLOS', bands: string[]): (number | null)[] {
  return bands.map((b) => rows.find((r) => r.model === model && r.class === cls && r.scenario_id === b)?.rmse_db ?? null)
}

export interface SensitivityCurve {
  scenario: string
  thresholds_db: number[]
  all_sites: number[]
  site_1_alone: number[]
}

export interface CurvesAtLoad {
  load: number
  reference_thresholds_db: number[]
  scenarios: SensitivityCurve[]
}

/** [threshold, coverage %] of one curve ("all" sites or site 1 alone). */
export function curvePoints(c: SensitivityCurve, which: 'all' | 'site1'): [number, number][] {
  const ys = which === 'all' ? c.all_sites : c.site_1_alone
  return c.thresholds_db.map((x, i) => [x, (ys[i] ?? Number.NaN) * 100])
}

/** The curves of the chosen load (the first recorded one when the choice is not recorded). */
export function curvesAt(curves: CurvesAtLoad[], load: number | null): CurvesAtLoad | null {
  return curves.find((c) => c.load === load) ?? curves[0] ?? null
}
