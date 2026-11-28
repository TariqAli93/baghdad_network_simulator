import { describe, expect, it } from 'vitest'

import type { ExperimentSummary, RunListItem, StudyAreaOut } from '@/api/generated/model'
import { carrierColor, countsByArea, defaultArea, ghz, keyOf, receiverKm2, sortRows, stamp } from '@/features/projects/util'

const area = (name: string, role: string): StudyAreaOut =>
  ({ name, role, approved: false, research_dataset: false, receiver_area_m: [1000, 800], variants: [] }) as unknown as StudyAreaOut

describe('projects display helpers', () => {
  it('formats recorded UTC stamps without converting them', () => {
    expect(stamp('2026-11-27T20:52:31+00:00')).toBe('2026-11-27 20:52')
    expect(stamp(null)).toBe('—')
  })

  it('formats carrier frequencies as the studio does', () => {
    expect(ghz(1.8e9)).toBe('1.8')
    expect(ghz(3.55e9)).toBe('3.55')
    expect(ghz(28e9)).toBe('28.0')
  })

  it('sorts stably both ways and keeps rows without a key last', () => {
    const rows = [{ k: '2026-01-02' }, { k: null }, { k: '2026-01-03' }, { k: '2026-01-01' }]
    expect(sortRows(rows, (r) => r.k, 'desc').map((r) => r.k)).toEqual(['2026-01-03', '2026-01-02', '2026-01-01', null])
    expect(sortRows(rows, (r) => r.k, 'asc').map((r) => r.k)).toEqual(['2026-01-01', '2026-01-02', '2026-01-03', null])
    expect(rows[0]!.k).toBe('2026-01-02') // input untouched
  })

  it('counts experiments, runs and invalid runs per study area', () => {
    const areas = [area('a', 'study district'), area('b', 'development fixture')]
    const experiments = [{ area: 'a' }, { area: 'a' }, { area: 'x' }] as ExperimentSummary[]
    const runs = [{ area: 'a', invalid: false }, { area: 'b', invalid: true }, { area: null, invalid: false }] as RunListItem[]
    const c = countsByArea(areas, experiments, runs)
    expect(c.get('a')).toEqual({ experiments: 2, runs: 1, invalidRuns: 0 })
    expect(c.get('b')).toEqual({ experiments: 0, runs: 1, invalidRuns: 1 })
  })

  it('opens on the active project, else the study district, else the first area', () => {
    const areas = [area('dev', 'development fixture'), area('study', 'study district')]
    expect(defaultArea(areas, 'dev')?.name).toBe('dev')
    expect(defaultArea(areas, null)?.name).toBe('study')
    expect(defaultArea(areas, 'gone')?.name).toBe('study')
    expect(defaultArea([area('only', 'x')], null)?.name).toBe('only')
    expect(defaultArea([], null)).toBeNull()
  })

  it('derives the receiver area in km² from the recorded rectangle', () => {
    expect(receiverKm2(area('a', 'x'))).toBeCloseTo(0.8)
  })

  it('takes a carrier colour from its preset, never inventing one', () => {
    const colors = { nr_3500: '#eb6834' }
    expect(carrierColor(colors, 'nr_3500.f3550b100', 'nr_3500')).toBe('#eb6834')
    expect(carrierColor(colors, 'nr_3500')).toBe('#eb6834')
    expect(carrierColor(colors, 'custom')).toBeNull()
    expect(carrierColor(undefined, 'nr_3500')).toBeNull()
  })

  it('turns recorded values into i18n key segments', () => {
    expect(keyOf('study district')).toBe('study_district')
    expect(keyOf('Provisional study area')).toBe('provisional_study_area')
  })
})
