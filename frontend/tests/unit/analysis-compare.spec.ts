import { describe, expect, it } from 'vitest'

import type { GridMeta } from '@/api/generated/model'
import { differenceGrid, diffStats, gridIssues, sharedRange, symmetricLimit } from '@/features/analysis/compare'

function meta(over: Partial<GridMeta> = {}): GridMeta {
  return {
    run_id: 'r',
    carrier: 'nr_3500',
    layer: 'sinr_db',
    key: 'nr_3500_sinr_db',
    shape: [2, 2],
    crs: { proj: '+proj=tmerc +lat_0=33.328 +lon_0=44.4085', center_lat: 33.328, center_lon: 44.4085 },
    x0: -5,
    y0: -5,
    cell_size_m: 10,
    unit: 'dB',
    source_dtype: 'float64',
    masked: true,
    nodata: '',
    corners_wgs84: [
      [44.40, 33.33],
      [44.41, 33.33],
      [44.41, 33.32],
      [44.40, 33.32],
    ],
    value_range: { min: -5, max: 30 },
    counts: { cells: 4, outdoor: 4, nan: 0, neg_inf: 0, pos_inf: 0 },
    recorded_counts: { cells: 4, outdoor: 4, nan: 0, neg_inf: 0, pos_inf: 0 },
    index_labels: null,
    sha256: '',
    bytes: 16,
    ...over,
  }
}

describe('gridIssues', () => {
  it('accepts two grids with the same geometry, unit and layer (carriers may differ)', () => {
    expect(gridIssues(meta(), meta({ carrier: 'c6g_8000', run_id: 'other' }))).toEqual([])
  })

  it('names every incompatible property', () => {
    const issues = gridIssues(meta(), meta({ shape: [3, 3], cell_size_m: 25, unit: 'dBm', layer: 'rx_power_dbm' }))
    expect(issues.map((i) => i.field).sort()).toEqual(['cell', 'layer', 'shape', 'unit'])
  })

  it('refuses a different projection or corners beyond the tolerance', () => {
    const shifted = meta({ corners_wgs84: [[44.4001, 33.33], [44.41, 33.33], [44.41, 33.32], [44.40, 33.32]] })
    expect(gridIssues(meta(), shifted).map((i) => i.field)).toEqual(['corners'])
    const crs = meta({ crs: { proj: '+proj=tmerc +lat_0=0', center_lat: 0, center_lon: 0 } })
    expect(gridIssues(meta(), crs).map((i) => i.field)).toEqual(['crs'])
  })

  it('refuses unmasked grids (the outdoor mask must be applied to both)', () => {
    expect(gridIssues(meta(), meta({ masked: false })).map((i) => i.field)).toEqual(['masked'])
  })
})

describe('differenceGrid', () => {
  it('subtracts A from B cell by cell', () => {
    const d = differenceGrid(new Float32Array([1, 2, 3, 4]), new Float32Array([2, 2, 1, 10]))
    expect(Array.from(d.values)).toEqual([1, 0, -2, 6])
    expect(d.finite).toBe(4)
  })

  it('leaves cells outside either outdoor mask out (NaN) and counts them', () => {
    const d = differenceGrid(new Float32Array([Number.NaN, 2, 3, Number.NaN]), new Float32Array([1, Number.NaN, 3, Number.NaN]))
    expect(Number.isNaN(d.values[0]!)).toBe(true)
    expect(Number.isNaN(d.values[1]!)).toBe(true)
    expect(d.values[2]).toBe(0)
    expect(d.onlyOne).toBe(2)
    expect(d.finite).toBe(1)
  })

  it('marks outdoor cells without a path in A or B as no path (-Infinity), never as a number', () => {
    const d = differenceGrid(new Float32Array([-Infinity, 5, -Infinity]), new Float32Array([3, -Infinity, -Infinity]))
    expect(Array.from(d.values)).toEqual([-Infinity, -Infinity, -Infinity])
    expect(d.noPath).toBe(3)
    expect(d.finite).toBe(0)
  })

  it('refuses arrays of different length', () => {
    expect(() => differenceGrid(new Float32Array(2), new Float32Array(3))).toThrow()
  })
})

describe('display statistics', () => {
  it('give median and mean over the finite cells only', () => {
    const s = diffStats(new Float32Array([1, 3, Number.NaN, -Infinity, 2, 10]))
    expect(s.n).toBe(4)
    expect(s.median).toBe(2.5)
    expect(s.mean).toBe(4)
  })

  it('give null for an empty grid', () => {
    expect(diffStats(new Float32Array([Number.NaN]))).toEqual({ n: 0, median: null, mean: null })
  })

  it('use a symmetric colour limit at the 99th percentile of |difference|, never below the floor', () => {
    const values = new Float32Array(Array.from({ length: 100 }, (_, i) => (i % 2 ? -1 : 1) * (i + 1)))
    // linear interpolation between ranks, as numpy.percentile (the legacy workspace's difference map)
    expect(symmetricLimit(values)).toBeCloseTo(99.01, 6)
    expect(symmetricLimit(new Float32Array([0, 0, 0]))).toBe(0.1)
    expect(symmetricLimit(new Float32Array([Number.NaN]))).toBe(0.1)
  })

  it('merge two value ranges into one shared range', () => {
    expect(sharedRange({ min: -3, max: 20 }, { min: 1, max: 40 })).toEqual({ min: -3, max: 40 })
    expect(sharedRange(null, { min: 1, max: 4 })).toEqual({ min: 1, max: 4 })
    expect(sharedRange(null, null)).toBeNull()
  })
})
