/**
 * Phase 5 planning helpers: the genetic algorithm against its greedy seed (never worse, the convergence by
 * generation, the settings checked against their ranges), the line-of-sight profile drawn from the backend's samples
 * (surface, line, first Fresnel zone and its 60 % boundary) and the station distribution's summary (stations to add as
 * one edit, lattice points without a roof, inside or outside the area).
 */
import { describe, expect, it } from 'vitest'

import type { DistributionOut, GaArm, GeneticComparison, LosProfileOut } from '@/api/generated/model'
import { distributionSummary, stationsToAdd } from '@/features/planning/distribute'
import { convergence, gaRequest, gaRows, gaSettingsValid, gaVerdict, GA_DEFAULTS } from '@/features/planning/genetic'
import { blockers, profileSamples, profileSeries, profileVerdict } from '@/features/planning/profile'

const arm = (o: Partial<GaArm>): GaArm => ({ selected: [], sites: 0, coverage: 0, fitness: 0, method: 'x', seconds: 0.1, ...o })

describe('genetic algorithm helpers', () => {
  const c = {
    greedy: arm({ selected: ['site-001', 'site-004', 'site-002'], sites: 3, coverage: 0.9134, fitness: 39.63, seconds: 0.2 }),
    genetic: arm({ selected: ['site-001', 'site-004', 'site-002', 'site-007', 'site-009'], sites: 5, coverage: 0.927, fitness: 28.02, generations: 25, evaluations: 582, history: [39.63, 30.1, 28.02, 28.02], seconds: 2.2 }),
    better: true,
  } as unknown as GeneticComparison

  it('puts both arms in one table on the same candidates', () => {
    const rows = gaRows(c)
    expect(rows.map((r) => r.arm)).toEqual(['greedy', 'genetic'])
    expect(rows[0]).toMatchObject({ sites: 3, fitness: 39.63, generations: null })
    expect(rows[1]).toMatchObject({ sites: 5, coverage: 0.927, generations: 25, evaluations: 582 })
  })

  it('says better or same, and flags a result worse than its seed (which must not happen)', () => {
    expect(gaVerdict(c)).toBe('better')
    expect(gaVerdict({ ...c, genetic: { ...c.genetic, fitness: 39.63 } } as GeneticComparison)).toBe('same')
    expect(gaVerdict({ ...c, genetic: { ...c.genetic, fitness: 40 } } as GeneticComparison)).toBe('worse')
  })

  it('draws the best fitness per generation from generation 0', () => {
    expect(convergence(c.genetic)).toEqual([[0, 39.63], [1, 30.1], [2, 28.02], [3, 28.02]])
    expect(convergence(arm({ history: null }))).toEqual([])
  })

  it('checks the settings against the backend ranges and sends only what was set', () => {
    expect(gaSettingsValid(GA_DEFAULTS)).toBe(true)
    expect(gaSettingsValid({ ...GA_DEFAULTS, population: 1 })).toBe(false)
    expect(gaSettingsValid({ ...GA_DEFAULTS, seed: 1.5 })).toBe(false)
    expect(gaSettingsValid({ ...GA_DEFAULTS, generations: 1001 })).toBe(false)
    expect(gaSettingsValid({ ...GA_DEFAULTS, penalty_per_point: -1 })).toBe(false)
    // the core's own constraints: the tournament (3) and the elite (2) need a population of 3; no zero penalty
    expect(gaSettingsValid({ ...GA_DEFAULTS, population: 2 })).toBe(false)
    expect(gaSettingsValid({ ...GA_DEFAULTS, population: 3 })).toBe(true)
    expect(gaSettingsValid({ ...GA_DEFAULTS, penalty_per_point: 0 })).toBe(false)
    expect(gaSettingsValid({ ...GA_DEFAULTS, penalty_per_point: 0.5 })).toBe(true)
    expect(gaRequest(GA_DEFAULTS)).toEqual({ seed: 42, population: 40, generations: 60, patience: 15, penalty_per_point: 10 })
  })
})

describe('line-of-sight profile helpers', () => {
  const p = {
    distance_m: 400,
    los: false,
    fresnel_clear: false,
    obstructions: [
      { building_id: 'way/1', start_m: 150, end_m: 170, height_m: 40, blocks: true },
      { building_id: 'way/2', start_m: 300, end_m: 310, height_m: 3, blocks: false },
    ],
    samples: [
      { d_m: 0, surface_m: 0, line_m: 30, fresnel_m: 0, building_id: null },
      { d_m: 150, surface_m: 40, line_m: 19.3, fresnel_m: 4.2, building_id: 'way/1' },
      { d_m: 400, surface_m: 0, line_m: 1.5, fresnel_m: 0, building_id: null },
      { d_m: 'bad', surface_m: 0, line_m: 0, fresnel_m: 0 },
    ],
  } as unknown as LosProfileOut

  it('reads the samples and drops malformed ones', () => {
    const s = profileSamples(p)
    expect(s).toHaveLength(3)
    expect(s[1]).toEqual({ d: 150, surface: 40, line: 19.3, fresnel: 4.2, building: 'way/1' })
  })

  it('draws the surface, the line and the Fresnel zone with its 60 % boundary', () => {
    const s = profileSeries(profileSamples(p))
    expect(s.surface).toEqual([[0, 0], [150, 40], [400, 0]])
    expect(s.line[1]).toEqual([150, 19.3])
    expect(s.upper[1]![1]).toBeCloseTo(23.5)
    expect(s.lower[1]![1]).toBeCloseTo(15.1)
    expect(s.clear60[1]![1]).toBeCloseTo(19.3 - 0.6 * 4.2)
  })

  it('classifies the path and lists the buildings that block it', () => {
    expect(profileVerdict(p)).toBe('blocked')
    expect(profileVerdict({ ...p, los: true } as LosProfileOut)).toBe('fresnel')
    expect(profileVerdict({ ...p, los: true, fresnel_clear: true } as LosProfileOut)).toBe('clear')
    expect(blockers(p).map((o) => o.building_id)).toEqual(['way/1'])
  })
})

describe('station distribution helpers', () => {
  const d = {
    radius_m: 370.7,
    spacing_m: 642.1,
    radius: { limited: null },
    stations: [{ station_id: 'S2', building_id: 'way/9' }, { station_id: 'S3', building_id: 'way/12' }],
    points: [
      { station_id: 'S2', building_id: 'way/9', inside_area: true, reason: null },
      { station_id: 'S3', building_id: 'way/12', inside_area: false, reason: null },
      { station_id: null, building_id: null, inside_area: false, reason: 'no eligible roof within reach' },
      { station_id: null, building_id: null, inside_area: true, reason: 'the nearest free roofs are closer than the spacing' },
    ],
    added: 2,
    unplaced: 2,
  } as unknown as DistributionOut

  it('summarises what is added and which lattice points found no roof', () => {
    expect(distributionSummary(d)).toEqual({ added: 2, unplaced: 2, unplacedInside: 1, unplacedOutside: 1, radiusM: 370.7, spacingM: 642.1, limited: null })
  })

  it('gives the new stations exactly as the core placed them', () => {
    expect(stationsToAdd(d)).toEqual(d.stations)
    expect(stationsToAdd(d)).not.toBe(d.stations)
  })
})
