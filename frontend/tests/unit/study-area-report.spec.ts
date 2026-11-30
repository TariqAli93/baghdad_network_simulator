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

describe('recorded not-fit reasons at display time', () => {
  const t = (key: string, v?: Record<string, unknown>) => `${key}${v ? JSON.stringify(v) : ''}`
  it('translates the known recorded sentences and keeps their numbers', async () => {
    const { reasonText } = await import('@/features/study-area/report')
    expect(reasonText('98.8 % of buildings have placeholder heights', t, 'ar')).toEqual({ text: 'analysis.validation.tr.placeholder{"pct":"98.8"}', translated: true })
    expect(reasonText('observation worklist incomplete: 0 of 81 buildings observed, 0 rows matching no building', t, 'ar')).toEqual({
      text: 'studyArea.fit.recorded.worklist{"observed":"0","listed":"81","unmatched":"0"}',
      translated: true,
    })
    expect(reasonText('observation worklist incomplete: 3 of 81 buildings observed, 1 rows matching no building, 2 observed with a method class their priority does not accept', t, 'ar').text).toBe(
      'studyArea.fit.recorded.worklistInsufficient{"observed":"3","listed":"81","unmatched":"1","insufficient":"2"}',
    )
    expect(reasonText('no building-height methodology is configured (configs/study_area.yaml, height_policy)', t, 'ar').text).toBe('studyArea.fit.recorded.noMethod')
  })
  it('shows an unknown text, and every text in English, as recorded', async () => {
    const { reasonText } = await import('@/features/study-area/report')
    expect(reasonText('the area is a development dataset, not the study district', t, 'ar')).toEqual({ text: 'the area is a development dataset, not the study district', translated: false })
    expect(reasonText('98.8 % of buildings have placeholder heights', t, 'en')).toEqual({ text: '98.8 % of buildings have placeholder heights', translated: false })
  })
})
