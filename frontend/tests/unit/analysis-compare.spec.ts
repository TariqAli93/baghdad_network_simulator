import { describe, expect, it } from 'vitest'

import type { GridMeta } from '@/api/generated/model'
import { cdfPoints, gridIssues, metricValue, runsFromQuery, sharedRange } from '@/features/analysis/compare'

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

describe('display helpers (the difference itself and its range are computed by bns.app.results)', () => {
  it('merge two value ranges into one shared range', () => {
    expect(sharedRange({ min: -3, max: 20 }, { min: 1, max: 40 })).toEqual({ min: -3, max: 40 })
    expect(sharedRange(null, { min: 1, max: 4 })).toEqual({ min: 1, max: 4 })
    expect(sharedRange(null, null)).toBeNull()
  })
})

describe('across runs', () => {
  it('reads ?runs=id1,id2 from the route without blanks or repeats', () => {
    expect(runsFromQuery('a, b,,a')).toEqual(['a', 'b'])
    expect(runsFromQuery(['a,b', 'c'])).toEqual(['a', 'b', 'c'])
    expect(runsFromQuery(undefined)).toEqual([])
  })

  it('shows coverage in percent and leaves missing metrics out', () => {
    expect(metricValue({ coverage: 0.912 }, 'coverage')).toBeCloseTo(91.2, 9)
    expect(metricValue({ sinr_median_db: 12.5 }, 'sinr_median_db')).toBe(12.5)
    expect(metricValue({ rate_p5_mbps: null }, 'rate_p5_mbps')).toBeNull()
  })

  it('scales CDF points for display and keeps positive values on a logarithmic axis', () => {
    const s = { x: [0, 2e6, 1e7], f: [0.2, 0.6, 1] }
    expect(cdfPoints(s, 1e-6, true)).toEqual([[2, 0.6], [10, 1]])
    expect(cdfPoints({ x: [-40, 3], f: [0.5, 1] }, 1, false)).toEqual([[-40, 0.5], [3, 1]])
  })
})
