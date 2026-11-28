/**
 * Display helpers of Analysis › Comparison. Nothing here is a scientific result: the cells, differences, ranges and
 * CDFs come from the backend (bns.app.results: difference_map, comparison_cdf, differences). The grid metadata check
 * is a display precondition only (the backend refuses a difference itself when the receiver grids differ).
 */
import type { GridMeta, ValueRange } from '@/api/generated/model'

export type GridField = 'layer' | 'unit' | 'shape' | 'cell' | 'crs' | 'corners' | 'masked'

export interface GridIssue {
  field: GridField
  a: string
  b: string
}

/** Corner tolerance in degrees (~1 mm at Baghdad): both grids come from the same local projection. */
const CORNER_TOL_DEG = 1e-8

function corners(m: GridMeta): string {
  return m.corners_wgs84.map((p) => p.map((v) => v.toFixed(6)).join(' ')).join(', ')
}

export function gridIssues(a: GridMeta, b: GridMeta): GridIssue[] {
  const out: GridIssue[] = []
  if (a.layer !== b.layer) out.push({ field: 'layer', a: a.layer, b: b.layer })
  if (a.unit !== b.unit) out.push({ field: 'unit', a: a.unit || '—', b: b.unit || '—' })
  if (a.shape.join('×') !== b.shape.join('×')) out.push({ field: 'shape', a: a.shape.join(' × '), b: b.shape.join(' × ') })
  if (a.cell_size_m !== b.cell_size_m) out.push({ field: 'cell', a: `${a.cell_size_m} m`, b: `${b.cell_size_m} m` })
  if (a.crs.proj !== b.crs.proj) out.push({ field: 'crs', a: a.crs.proj, b: b.crs.proj })
  const sameCorners =
    a.corners_wgs84.length === b.corners_wgs84.length &&
    a.corners_wgs84.every((p, i) => p.every((v, k) => Math.abs(v - (b.corners_wgs84[i]?.[k] ?? Number.NaN)) <= CORNER_TOL_DEG))
  if (!sameCorners) out.push({ field: 'corners', a: corners(a), b: corners(b) })
  if (!a.masked || !b.masked) out.push({ field: 'masked', a: String(a.masked), b: String(b.masked) })
  return out
}

/** One colour range for two maps shown side by side. */
export function sharedRange(a: ValueRange | null | undefined, b: ValueRange | null | undefined): ValueRange | null {
  if (!a && !b) return null
  if (!a) return { ...b! }
  if (!b) return { ...a }
  return { min: Math.min(a.min, b.min), max: Math.max(a.max, b.max) }
}

/** Run ids from the route (`?runs=id1,id2`: the Projects screen links here), without blanks or repeats. */
export function runsFromQuery(value: unknown): string[] {
  const raw = Array.isArray(value) ? value.join(',') : typeof value === 'string' ? value : ''
  return [...new Set(raw.split(',').map((s) => s.trim()).filter(Boolean))]
}

export interface CdfSeries {
  name: string
  color: string
  dashed: boolean
  x: number[]
  f: number[]
}

/** CDF points for a chart, x scaled for display (Mbit/s); a logarithmic axis keeps positive values only. */
export function cdfPoints(s: Pick<CdfSeries, 'x' | 'f'>, scale: number, log: boolean): [number, number][] {
  const out: [number, number][] = []
  s.x.forEach((x, i) => {
    const v = x * scale
    if (Number.isFinite(v) && (!log || v > 0)) out.push([v, s.f[i]!])
  })
  return out
}

/** Metric of a band-table row for the metric-vs-frequency chart (coverage shown in %). */
export type RunMetric = 'coverage' | 'sinr_median_db' | 'rate_p5_mbps' | 'rate_median_mbps'
export function metricValue(row: Record<string, unknown>, metric: RunMetric): number | null {
  const v = row[metric]
  if (typeof v !== 'number' || !Number.isFinite(v)) return null
  return metric === 'coverage' ? v * 100 : v
}
