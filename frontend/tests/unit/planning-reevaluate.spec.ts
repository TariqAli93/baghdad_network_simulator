import { describe, expect, it } from 'vitest'

import type { AutoPlan, AutoPlanStatus, HistoryRow, ReevaluationDefaults } from '@/api/generated/model'
import { autoPlanState, changedValues, designSignature, formFromDefaults, historySteps, inRange, keptPlan, seriesCase, seriesPoints } from '@/features/planning/reevaluate'

const row = (step: number, candidate: string, coverage: number, before: number, selected = false): HistoryRow => ({
  scenario: 'nr_3500',
  step,
  candidate,
  coverage_if_added: coverage,
  coverage_before: before,
  change: coverage - before,
  selected,
})

describe('selection history', () => {
  it('groups the recorded rows by step, best candidate first, the chosen one marked', () => {
    const rows = [row(2, 'site-002', 0.7, 0.6), row(1, 'site-001', 0.5, 0), row(1, 'site-002', 0.6, 0, true), row(2, 'site-001', 0.9, 0.6, true), { ...row(1, 'site-009', 1, 0), scenario: 'nr_28000' }]
    const steps = historySteps(rows, 'nr_3500')
    expect(steps.map((s) => s.step)).toEqual([1, 2])
    expect(steps[0]!.chosen).toBe('site-002')
    expect(steps[0]!.candidates.map((c) => c.candidate)).toEqual(['site-002', 'site-001'])
    expect(steps[1]!.before).toBe(0.6)
  })
})

describe('sites vs frequency', () => {
  it('names the recorded case and keeps points in frequency order', () => {
    const s = { threshold_db: -10, load: 0.5, variant: 'osm', points: [{ frequency_ghz: 28, sites: 4 }, { frequency_ghz: 3.5, sites: 2 }] }
    expect(seriesCase(s)).toEqual({ threshold: '−10', load: '0.5', variant: 'osm' })
    expect(seriesPoints(s as never)).toEqual([[3.5, 2], [28, 4]])
    expect(seriesCase({ threshold_db: null, load: null, variant: null })).toEqual({ threshold: '—', load: '—', variant: '—' })
  })
})

const defaults = { selected: ['site-003', 'site-001'], interference_activity: 1, coverage_threshold: -10, target: 0.95 } as ReevaluationDefaults

describe('re-evaluation form', () => {
  it('starts from exactly the recorded values', () => {
    const f = formFromDefaults(defaults)
    expect(f).toEqual({ sites: ['site-003', 'site-001'], interference_activity: 1, coverage_threshold: -10, target: 0.95 })
    expect(changedValues(defaults, f)).toEqual([])
    expect(changedValues(defaults, { ...f, sites: ['site-001', 'site-003'] })).toEqual([])
  })

  it('names every changed value (threshold, load and target make a sensitivity case)', () => {
    const f = { ...formFromDefaults(defaults), interference_activity: 0.5, target: 0.9, sites: ['site-001'] }
    expect(changedValues(defaults, f)).toEqual(['interference_activity', 'target', 'sites'])
  })

  it('checks values against the core ranges', () => {
    expect(inRange(0.5, [0, 1])).toBe(true)
    expect(inRange(1.5, [0, 1])).toBe(false)
    expect(inRange(Number.NaN, [0, 1])).toBe(false)
    expect(inRange(3, undefined)).toBe(true)
  })
})

const status = (over: Partial<AutoPlanStatus> = {}): AutoPlanStatus => ({
  carrier: 'nr_3500',
  available: true,
  candidates: ['S1', 'S2'],
  jobs: 6,
  cached: 6,
  missing: 0,
  complete: true,
  baseline_target: 0.95,
  ranges: { coverage_target: [0.5, 1] },
  method: 'greedy',
  ...over,
})

describe('automatic planning', () => {
  it('refuses without two transmitters or with missing traces, never traces', () => {
    expect(autoPlanState(undefined, null, null)).toBe('loading')
    expect(autoPlanState(status({ available: false }), null, null)).toBe('unavailable')
    expect(autoPlanState(status({ complete: false, missing: 3, cached: 3 }), null, null)).toBe('missing')
    expect(autoPlanState(status(), null, null)).toBe('ready')
    expect(autoPlanState(status(), null, new Error('x'))).toBe('error')
  })

  it('emits the plan to keep as a patch of the planned carrier only (and the stations it gives at plan time)', () => {
    const plan = {
      carrier_id: 'nr_3500',
      selected: ['S2'],
      target: 0.9,
      coverage_after: [0.93],
      target_reached: true,
      patch: { S1: { nr_3500: false }, S2: { nr_3500: true } },
      kept_stations: [{ station_id: 'S1', enabled: true }, { station_id: 'S2', enabled: true }],
    } as unknown as AutoPlan
    expect(autoPlanState(status(), plan, null)).toBe('planned')
    expect(autoPlanState(status({ carrier: 'nr_28000' }), plan, null)).toBe('ready')
    const kept = keptPlan(plan)
    expect(kept.patch).toEqual({ S1: { nr_3500: false }, S2: { nr_3500: true } })
    expect(kept).toMatchObject({ carrier: 'nr_3500', selected: ['S2'], target: 0.9, coverage: 0.93, targetReached: true })
    expect(kept.patch.S1).not.toBe((plan.patch as Record<string, unknown>).S1)
    expect(kept.stations[0]).not.toBe(plan.kept_stations[0])
  })

  it('signs a design so answers for an older design can be recognised', () => {
    expect(designSignature({ a: 1 }, 'nr_3500')).toBe(designSignature({ a: 1 }, 'nr_3500'))
    expect(designSignature({ a: 2 }, 'nr_3500')).not.toBe(designSignature({ a: 1 }, 'nr_3500'))
    expect(designSignature(null, 'nr_3500')).toBeNull()
  })
})
