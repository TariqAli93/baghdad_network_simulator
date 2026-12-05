import { describe, expect, it } from 'vitest'

import type { PlanBand, SitePlanRow } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { candidateRoofs, coverageCurve, degradingAdditions, excludedStations, maxSites, planCriterion, selectedSites } from '@/features/planning/plan'

const roofsFc = {
  type: 'FeatureCollection',
  features: [
    { type: 'Feature', geometry: { type: 'Point', coordinates: [44.4066, 33.3268] }, properties: { site_id: 'site-001', building_id: 'way/919688856', antenna_height_m: 58, roof_height_m: 55, roof_height_category: 'observed' } },
    { type: 'Feature', geometry: { type: 'Point', coordinates: [44.41, 33.33] }, properties: { site_id: 'site-002', building_id: null } },
    { type: 'Feature', geometry: { type: 'Polygon', coordinates: [] }, properties: { site_id: 'bad' } },
    { type: 'Feature', geometry: { type: 'Point', coordinates: [44.41, 33.33] }, properties: {} },
  ],
}

const band = (over: Partial<PlanBand>): PlanBand =>
  ({ coverage_after: [], steps: [], degrading_additions: [], selected: [], scenario_id: 'lte_1800', ...over }) as PlanBand

describe('recorded site plans', () => {
  it('reads candidate roofs and skips malformed features', () => {
    const r = candidateRoofs(roofsFc)
    expect(r.map((x) => x.id)).toEqual(['site-001', 'site-002'])
    expect(r[0]).toEqual({ id: 'site-001', lon: 44.4066, lat: 33.3268, buildingId: 'way/919688856', antennaHeightM: 58, roofHeightM: 55, roofCategory: 'observed' })
    expect(r[1]!.roofHeightM).toBeNull()
    expect(candidateRoofs(null)).toEqual([])
  })

  it('draws the coverage curve from the recorded coverage before the first choice and after each choice', () => {
    const b = band({ coverage_after: [0.6, 0.9, 0.97], steps: [{ step: 1, candidate: 'site-001', coverage_before: 0, coverage_after: 0.6, change: 0.6 }] })
    expect(coverageCurve(b)).toEqual([[0, 0], [1, 60], [2, 90], [3, 97]])
    // without a selection history, no point is invented at zero sites
    expect(coverageCurve(band({ coverage_after: [0.5] }))).toEqual([[1, 50]])
  })

  it('lists evaluated additions that would have lowered coverage', () => {
    const b = band({ degrading_additions: [{ step: 2, candidate: 'site-007', change: -0.012 }, 'junk'] })
    expect(degradingAdditions(b)).toEqual([{ step: 2, candidate: 'site-007', change: -0.012 }])
  })

  it('keeps the selection order and marks sites without a recorded roof', () => {
    const s = selectedSites(band({ selected: ['site-002', 'site-009'] }), candidateRoofs(roofsFc))
    expect(s.map((x) => [x.order, x.id, x.roof?.id ?? null])).toEqual([[1, 'site-002', 'site-002'], [2, 'site-009', null]])
  })

  it('reads the threshold and load the plan recorded', () => {
    const rows = [{ run: 'r1', threshold_db: -10, load: 1, overrides: false }] as SitePlanRow[]
    expect(planCriterion({ run_id: 'r1' }, rows)).toEqual({ thresholdDb: -10, load: 1, overrides: false })
    expect(planCriterion({ run_id: 'r2' }, rows)).toBeNull()
  })

  it('extends the chart to the longest selection, at least one site', () => {
    expect(maxSites([band({ coverage_after: [0.5] }), band({ coverage_after: [0.2, 0.4, 0.6] })])).toBe(3)
    expect(maxSites([])).toBe(1)
  })
})

describe('objective search refusals', () => {
  it('keeps the excluded stations and their reasons of a no_eligible_candidates refusal', () => {
    const excluded = [{ station: 'S1', reasons: ['rooftop_rule'] }, { station: 'S2', reasons: ['rooftop_rule', 'no_enabled_carrier'] }]
    expect(excludedStations(new ApiError(422, 'no_eligible_candidates', 'No station satisfies the constraints', { excluded }))).toEqual(excluded)
    expect(excludedStations(new ApiError(422, 'locked_station_constraints', 'Locked', { excluded: [excluded[0]] }))).toEqual([excluded[0]])
    expect(excludedStations(new ApiError(409, 'traces_missing', 'missing', { missing: 9 }))).toEqual([])
    expect(excludedStations(new Error('x'))).toEqual([])
    expect(excludedStations(new ApiError(422, 'no_eligible_candidates', 'x', { excluded: [{ station: 1 }] }))).toEqual([])
  })
})
