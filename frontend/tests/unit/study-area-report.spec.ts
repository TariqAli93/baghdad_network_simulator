import { describe, expect, it } from 'vitest'

import { categoryRows, readReport } from '@/features/study-area/report'

describe('data-quality report reading', () => {
  it('reads the recorded fields and leaves missing ones missing', () => {
    const f = readReport({
      fit_for_research: false,
      not_fit_reasons: ['99.4 % of buildings have placeholder heights'],
      observation_worklist: { listed: 81, observed: 0, unmatched: 0, missing: ['way/1', 'way/2'], insufficient: [] },
      height_model: { name: 'synthetic_urban', approved: false, seed: 42, params: { scenario: 'baseline' }, synthetic: { buildings: 3 } },
      height_warnings: [{ building_id: 'way/645196998', warning: "implausible building:levels='0' ignored" }, { nope: 1 }],
      footprint_area_m2: 574602.8,
      built_share_of_receiver_area_percent: 35.8,
    })
    expect(f.fitForResearch).toBe(false)
    expect(f.notFitReasons).toHaveLength(1)
    expect(f.worklist).toEqual({ listed: 81, observed: 0, unmatched: 0, missing: ['way/1', 'way/2'], insufficient: [] })
    expect(f.heightModel).toEqual({ name: 'synthetic_urban', scenario: 'baseline', seed: 42, approved: false, synthetic: true })
    expect(f.heightWarnings).toEqual([{ buildingId: 'way/645196998', warning: "implausible building:levels='0' ignored" }])
    expect(f.footprintAreaM2).toBeCloseTo(574602.8)
  })

  it('has no worklist, fitness or model when the report does not record them', () => {
    const f = readReport({ buildings: 10 })
    expect(f.worklist).toBeNull()
    expect(f.fitForResearch).toBeNull()
    expect(f.heightModel).toBeNull()
    expect(f.builtSharePercent).toBeNull()
    expect(readReport(null).notFitReasons).toEqual([])
  })

  it('lists display categories observed first, shares of all buildings, unknown categories last', () => {
    const rows = categoryRows({ synthetic: 2507, observed: 10, estimated: 4, other: 1 }, 2522)
    expect(rows.map((r) => r.category)).toEqual(['observed', 'estimated', 'synthetic', 'placeholder', 'other'])
    expect(rows.find((r) => r.category === 'placeholder')).toEqual({ category: 'placeholder', count: 0, share: 0 })
    expect(rows[0]!.share).toBeCloseTo(10 / 2522)
    expect(categoryRows(undefined, 0)[0]!.share).toBeNull()
  })
})
