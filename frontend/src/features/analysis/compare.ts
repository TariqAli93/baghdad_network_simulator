/**
 * Display-only comparison of two recorded result grids (Analysis › Comparison › two runs).
 *
 * Nothing here is a scientific result: the cells are the runs' recorded Float32 values (masked by the backend,
 * NaN outside the outdoor mask, −∞ where no path reached the cell). A difference grid is drawn only when the
 * backend metadata shows the two grids describe the same cells (same layer, unit, shape, cell size, projection
 * and corners); otherwise the screen refuses and names the differing properties.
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

export interface DifferenceGrid {
  /** B − A in the recorded (SI) unit; NaN outside either outdoor mask; −∞ where A or B has no path */
  values: Float32Array
  /** cells with a finite difference */
  finite: number
  /** outdoor in both runs, but no path in A or in B */
  noPath: number
  /** outdoor in one run only (different scenes) */
  onlyOne: number
}

export function differenceGrid(a: Float32Array, b: Float32Array): DifferenceGrid {
  if (a.length !== b.length) throw new Error(`grid sizes differ: ${a.length} ≠ ${b.length}`)
  const values = new Float32Array(a.length)
  let finite = 0
  let noPath = 0
  let onlyOne = 0
  for (let i = 0; i < a.length; i++) {
    const va = a[i]!
    const vb = b[i]!
    const outA = !Number.isNaN(va)
    const outB = !Number.isNaN(vb)
    if (!outA || !outB) {
      values[i] = Number.NaN
      if (outA !== outB) onlyOne++
      continue
    }
    if (!Number.isFinite(va) || !Number.isFinite(vb)) {
      values[i] = -Infinity
      noPath++
      continue
    }
    values[i] = vb - va
    finite++
  }
  return { values, finite, noPath, onlyOne }
}

function finiteSorted(values: Float32Array, abs = false): number[] {
  const out: number[] = []
  for (const v of values) if (Number.isFinite(v)) out.push(abs ? Math.abs(v) : v)
  return out.sort((x, y) => x - y)
}

/** Percentile with linear interpolation between ranks (numpy.percentile's default). */
function percentile(sorted: number[], q: number): number {
  const pos = (sorted.length - 1) * q
  const lo = Math.floor(pos)
  const hi = Math.ceil(pos)
  return sorted[lo]! + (sorted[hi]! - sorted[lo]!) * (pos - lo)
}

export interface DiffStats {
  n: number
  median: number | null
  mean: number | null
}

/** Median and mean over the finite cells: a display statistic of the difference grid, not a run result. */
export function diffStats(values: Float32Array): DiffStats {
  const s = finiteSorted(values)
  if (!s.length) return { n: 0, median: null, mean: null }
  return { n: s.length, median: percentile(s, 0.5), mean: s.reduce((x, y) => x + y, 0) / s.length }
}

/** Symmetric colour limit of a difference map: 99th percentile of |B − A| (as the legacy workspace), at least `floor`. */
export function symmetricLimit(values: Float32Array, floor = 0.1): number {
  const s = finiteSorted(values, true)
  return s.length ? Math.max(percentile(s, 0.99), floor) : floor
}

/** One colour range for two maps shown side by side. */
export function sharedRange(a: ValueRange | null | undefined, b: ValueRange | null | undefined): ValueRange | null {
  if (!a && !b) return null
  if (!a) return { ...b! }
  if (!b) return { ...a }
  return { min: Math.min(a.min, b.min), max: Math.max(a.max, b.max) }
}
