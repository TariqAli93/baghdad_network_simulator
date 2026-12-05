import { describe, expect, it } from 'vitest'

import type { Job } from '@/api/generated/model'
import { importedStations, jobRequest, progressView, refusalText, retryAllowance, runCarriers, scheduleIso, stillCurrent } from '@/features/studio/actions'
import { signature, type ExperimentConfig, type StationRecord } from '@/features/studio/store'

const job = (over: Partial<Job>): Job =>
  ({
    job_id: 'j',
    kind: 'workspace_run',
    state: 'running',
    execution: 'Running',
    experiment: { id: 'e', name: 'E' },
    carriers: ['lte_1800'],
    done: 1,
    total: 3,
    committed: 1,
    retries: 1,
    evaluating: false,
    current: { scenario: 'lte_1800', station: 'S2', sector: 2, bearing_deg: 120 },
    attempts: [],
    elapsed_seconds: 41.6,
    remaining_seconds: 75,
    checkpoints: [{ ts: 't', traces_committed: 1, cached: 2, to_trace: 3 }],
    log_tail: [],
    ...over,
  }) as unknown as Job

describe('studio run control', () => {
  it('runs only requested carriers a station transmits on and reports the others (mixed 4G/5G/6G plans)', () => {
    // a mixed plan: manual stations each joined one carrier, none transmits on nr_28000
    const validation = [
      { carrier_id: 'lte_1800', transmitting_stations: ['S1'] },
      { carrier_id: 'nr_3500', transmitting_stations: ['S3'] },
      { carrier_id: 'c6g_8000', transmitting_stations: ['S4'] },
      { carrier_id: 'c6g_15000', transmitting_stations: ['S2'] },
      { carrier_id: 'nr_28000', transmitting_stations: [] },
    ]
    const all = ['lte_1800', 'nr_3500', 'c6g_8000', 'c6g_15000', 'nr_28000']
    expect(runCarriers(all, validation)).toEqual({ run: ['lte_1800', 'nr_3500', 'c6g_8000', 'c6g_15000'], silent: ['nr_28000'] })
    expect(runCarriers(['nr_28000'], validation)).toEqual({ run: [], silent: ['nr_28000'] })
    // no validation yet, or a carrier it does not list: the server decides (it refuses no_transmitter)
    expect(runCarriers(all, null)).toEqual({ run: all, silent: [] })
    expect(runCarriers(['custom_1'], validation)).toEqual({ run: ['custom_1'], silent: [] })
  })

  it('passes the run coverage target with the job (Simulate and Run again), never an invented one', () => {
    expect(jobRequest('exp-1', ['lte_1800', 'nr_3500'], 0.95)).toEqual({ kind: 'workspace_run', experiment_id: 'exp-1', carriers: ['lte_1800', 'nr_3500'], coverage_target: 0.95 })
    // no target from the backend: the job carries none (the run script then takes the configured one)
    expect(jobRequest('exp-1', ['lte_1800'], null)).toEqual({ kind: 'workspace_run', experiment_id: 'exp-1', carriers: ['lte_1800'] })
    expect(jobRequest('exp-1', ['lte_1800'], Number.NaN)).not.toHaveProperty('coverage_target')
  })

  it('shows the retry allowance the estimate includes, capped like the core', () => {
    expect(retryAllowance(0.12, 0.5)).toBe(12)
    expect(retryAllowance(0.8, 0.5)).toBe(50)
    expect(retryAllowance(null, 0.5)).toBeNull()
    expect(retryAllowance(0, 0.5)).toBeNull()
  })

  it('lays out the job progress as the legacy workspace: current sector, cached/new/committed/left', () => {
    const v = progressView(job({}))
    expect(v.current).toEqual({ carrier: 'lte_1800', station: 'S2', sector: '2', bearing: 120 })
    expect([v.cached, v.toTrace, v.committed, v.left]).toEqual([2, 3, 1, 2])
    expect([v.elapsed, v.remaining, v.retries]).toEqual([41.6, 75, 1])
    const fresh = progressView(job({ current: null, checkpoints: [], committed: 0, total: 3 }))
    expect(fresh.current).toBeNull()
    expect([fresh.cached, fresh.toTrace, fresh.left]).toEqual([0, 3, 3])
  })

  it('words every refusal code of the core and nothing else', () => {
    for (const code of ['not_a_network', 'no_area', 'dataset_unavailable', 'sectors_unsupported', 'building_missing', 'monument', 'no_jobs', 'jobs_differ'])
      expect(refusalText(code, {}).key).toBe(`studio.reopen.refused.${code}`)
    expect(refusalText('something_new', {}).key).toBe('studio.reopen.refused.other')
    expect(refusalText(null, { a: 1 })).toEqual({ key: 'studio.reopen.refused.other', values: { a: 1 } })
  })
})

describe('scheduling a run (A17)', () => {
  it('turns the local start time into an ISO time in UTC and adds it to the job request', () => {
    const iso = scheduleIso('2026-11-29T01:00')
    expect(iso).toBe(new Date('2026-11-29T01:00').toISOString())
    expect(iso?.endsWith('Z')).toBe(true)
    expect(scheduleIso('')).toBeNull()
    expect(scheduleIso('not a time')).toBeNull()
    expect(jobRequest('e', ['lte_1800'], 0.95, iso).not_before).toBe(iso)
    expect('not_before' in jobRequest('e', ['lte_1800'], 0.95, null)).toBe(false)
  })
})

describe('design actions', () => {
  it('drops an answer computed for an older design (an edit made meanwhile is never undone)', () => {
    const a = { experiment_id: 'e', name: 'A', stations: [], carriers: [], radio: {}, modified_utc: 't' } as unknown as ExperimentConfig
    const edited = { ...a, name: 'B' } as ExperimentConfig
    const touched = { ...a, modified_utc: 'later' } as ExperimentConfig        // times are not part of the design
    expect(stillCurrent(signature(a), a)).toBe(true)
    expect(stillCurrent(signature(a), touched)).toBe(true)
    expect(stillCurrent(signature(a), edited)).toBe(false)
    expect(stillCurrent(signature(a), null)).toBe(false)
  })
})

describe('station import (A4)', () => {
  const station = (id: string) => ({ station_id: id, x: 1, y: 2, antenna_height_m: 30, mount: 'rooftop', carriers: null }) as unknown as StationRecord
  const config = (ids: string[]) => ({ experiment_id: 'e', name: 'A', stations: ids.map(station), carriers: [], radio: {}, modified_utc: 't' }) as unknown as ExperimentConfig

  it('appends the placed stations to the design the preview was computed for', () => {
    const sent = config(['S1'])
    const out = importedStations(sent, signature(sent), [station('S2'), station('S3')])
    expect(out).toEqual({ ok: true, stations: [station('S1'), station('S2'), station('S3')], added: ['S2', 'S3'] })
  })

  it('ignores an answer for an older design, an empty answer and a station id already taken', () => {
    const sent = config(['S1'])
    expect(importedStations(config(['S1', 'S9']), signature(sent), [station('S2')])).toEqual({ ok: false, reason: 'outdated' })
    expect(importedStations(null, signature(sent), [station('S2')])).toEqual({ ok: false, reason: 'outdated' })
    expect(importedStations(sent, signature(sent), [])).toEqual({ ok: false, reason: 'empty' })
    expect(importedStations(sent, signature(sent), [station('S1')])).toEqual({ ok: false, reason: 'ids_taken' })
  })
})
