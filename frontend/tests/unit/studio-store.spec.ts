import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { reactive } from 'vue'

import { onDetail, pendingRunReady } from '@/features/studio/data'
import { resultState, type ResultInput } from '@/features/studio/design'
import { issueText, short } from '@/features/studio/issues'
import { changes, recoverable, type Difference } from '@/features/studio/lifecycle'
import { clone, newCarrier, normalized, onCarrier, setStationValue, signature, useStudioStore, type ExperimentConfig, type StationRecord } from '@/features/studio/store'

function station(id: string, extra: Partial<StationRecord> = {}): StationRecord {
  return {
    station_id: id,
    x: -177.9,
    y: -131.2,
    antenna_height_m: 58,
    mount: 'rooftop',
    tx_power_dbm: 46,
    pattern: 'tr38901',
    sectors: 3,
    azimuth_deg: 0,
    downtilt_deg: 10,
    building_id: 'way/1',
    roof_height_m: 55,
    height_category: 'observed',
    meets_site_rule: true,
    enabled: true,
    origin: 'manual',
    antenna_position: 'rule',
    source_run: null,
    carriers: null,
    ...extra,
  }
}

function config(stations: StationRecord[] = [station('S1')]): ExperimentConfig {
  return {
    experiment_id: 'exp-1',
    name: 'Test',
    area: 'tahrir_bab_al_sharqi_study',
    variant: 'v',
    profile: 'preview',
    cell_size_m: 25,
    rays_per_site: 1e8,
    backend: 'cpu',
    rx_height_m: 1.5,
    radio: { coverage_threshold: -10, interference_activity: 1, noise_figure_db: 9, rain_rate_mm_h: 0 },
    carriers: [
      { id: 'lte_1800', preset: 'lte_1800', frequency_hz: 1.8e9, bandwidth_hz: 20e6, selected: true },
      { id: 'nr_3500', preset: 'nr_3500', frequency_hz: 3.5e9, bandwidth_hz: 100e6, selected: true },
    ],
    stations,
    template: {},
    created_utc: '2026-11-28T10:00:00+00:00',
    modified_utc: '2026-11-28T10:00:00+00:00',
    origin: {},
    notes: '',
    schema: 1,
  }
}

describe('studio working copy', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('clones reactive data and keeps NaN (a missing recorded value)', () => {
    const c = clone(reactive({ a: [reactive({ b: Number.NaN })] }))
    expect(Number.isNaN(c.a[0]!.b)).toBe(true)
    expect(() => structuredClone(c)).not.toThrow()
  })

  it('is unsaved only when the configuration really differs from the saved one', () => {
    const s = useStudioStore()
    s.load({ config: config(), sha256: 'a' })
    expect(s.dirty).toBe(false)
    s.edit((d) => (d.radio.interference_activity = 0.5))
    expect(s.dirty).toBe(true)
    s.edit((d) => (d.radio.interference_activity = 1))
    expect(s.dirty).toBe(false) // edited back: the same configuration
    s.edit((d) => (d.modified_utc = 'later')) // times are not part of the signature
    expect(s.dirty).toBe(false)
  })

  it('treats a station without the carriers key like one with null (the workspace signature)', () => {
    const a = config()
    const b = clone(a)
    delete (b.stations[0] as Partial<StationRecord>).carriers
    expect(signature(a)).toBe(signature(b))
    b.stations[0]!.carriers = []
    expect(signature(a)).not.toBe(signature(b)) // an explicit empty list transmits on no carrier
  })

  it('undoes and redoes configuration edits, and reverts to the saved version', () => {
    const s = useStudioStore()
    s.load({ config: config([station('S1'), station('S2')]), sha256: 'a' })
    s.edit((d) => (d.stations[0]!.tx_power_dbm = 40))
    s.remove('S2')
    expect(s.stations.map((x) => x.station_id)).toEqual(['S1'])
    s.undo()
    expect(s.stations).toHaveLength(2)
    s.undo()
    expect(s.stations[0]!.tx_power_dbm).toBe(46)
    s.redo()
    expect(s.stations[0]!.tx_power_dbm).toBe(40)
    s.revert()
    expect(s.dirty).toBe(false)
    s.undo() // a revert is undoable
    expect(s.stations[0]!.tx_power_dbm).toBe(40)
  })

  it('keeps edits made while a save was running', () => {
    const s = useStudioStore()
    s.load({ config: config(), sha256: 'a' })
    s.edit((d) => (d.name = 'Sent'))
    const sent = clone(s.config!)
    s.edit((d) => (d.notes = 'typed meanwhile'))
    s.markSaved({ config: { ...sent, modified_utc: 'T2' }, sha256: 'b' }, sent)
    expect(s.saved!.sha256).toBe('b')
    expect(s.config!.notes).toBe('typed meanwhile')
    expect(s.config!.modified_utc).toBe('T2')
    expect(s.dirty).toBe(true)
    s.markSaved({ config: { ...s.config!, modified_utc: 'T3' }, sha256: 'c' }, clone(s.config!))
    expect(s.dirty).toBe(false)
  })

  it('selects one station, toggles with Ctrl and selects a range with Shift', () => {
    const s = useStudioStore()
    s.load({ config: config(['S1', 'S2', 'S3', 'S4'].map((id) => station(id))), sha256: 'a' })
    s.select('S1')
    s.select('S3', 'toggle')
    expect(s.selected).toEqual(['S1', 'S3'])
    s.select('S1', 'toggle')
    expect(s.selected).toEqual(['S3'])
    s.select('S2')
    s.select('S4', 'range')
    expect(s.selected).toEqual(['S2', 'S3', 'S4'])
    expect(s.primary).toBe('S4')
    s.editSelected((x) => setStationValue(x, 'tx_power_dbm', 30))
    expect(s.stations.map((x) => x.tx_power_dbm)).toEqual([46, 30, 30, 30])
    s.undo() // one bulk edit is one undo step
    expect(s.stations.map((x) => x.tx_power_dbm)).toEqual([46, 46, 46, 46])
    s.removeSelected()
    expect(s.stations.map((x) => x.station_id)).toEqual(['S1'])
    expect(s.selected).toEqual([])
  })
})

describe('station values (the workspace data model)', () => {
  it('derives the values on a carrier as on_carrier selects them', () => {
    const all = station('S1')
    expect(onCarrier(all, 'nr_3500')?.tx_power_dbm).toBe(46)
    expect(onCarrier({ ...all, enabled: false }, 'nr_3500')).toBeNull()
    const own = station('S2', { carriers: [{ carrier_id: 'lte_1800', tx_power_dbm: 40, pattern: 'tr38901', sectors: 3, azimuth_deg: 15, downtilt_deg: 4, enabled: true }] })
    expect(onCarrier(own, 'lte_1800')?.azimuth_deg).toBe(15)
    expect(onCarrier(own, 'nr_3500')).toBeNull()
    expect(onCarrier(station('S3', { carriers: [] }), 'lte_1800')).toBeNull()
  })

  it('reads a station saved without the carriers key (older files) as one on every selected carrier', () => {
    const old = station('S1')
    delete (old as Partial<StationRecord>).carriers
    expect(onCarrier(old, 'lte_1800')?.tx_power_dbm).toBe(46)
    const c = normalized(config([old]))
    expect(c.stations[0]!.carriers).toBeNull()
    expect(signature(c)).toBe(signature(config([old])))
  })

  it('own carriers take the station values; a value set on the station is set on each own carrier', () => {
    const s = station('S1')
    s.carriers = [newCarrier(s, 'lte_1800', true), newCarrier(s, 'nr_3500', false)]
    expect(s.carriers.map((c) => [c.carrier_id, c.enabled])).toEqual([['lte_1800', true], ['nr_3500', false]])
    expect(s.carriers[0]!.tx_power_dbm).toBe(46)
    const n = newCarrier({ ...s, tx_power_dbm: 1 }, 'c6g_8000')
    expect(n.tx_power_dbm).toBe(46) // the first own carrier that is on, not the station's value
    setStationValue(s, 'azimuth_deg', -30)
    expect(s.carriers!.map((c) => c.azimuth_deg)).toEqual([330, 330])
  })
})

describe('a saved run asked for by the address (/studio?run=…)', () => {
  it('waits until the experiment being opened has loaded, so loading it cannot replace the run with the design', () => {
    // a fresh tab: the experiment list is not there yet, or an experiment is about to be chosen from it
    expect(pendingRunReady({ experimentId: null, loaded: null, listed: undefined })).toBe(false)
    expect(pendingRunReady({ experimentId: null, loaded: null, listed: 3 })).toBe(false)
    // chosen (or opened from Projects), not loaded yet, or another one still shown
    expect(pendingRunReady({ experimentId: 'exp-1', loaded: null, listed: undefined })).toBe(false)
    expect(pendingRunReady({ experimentId: 'exp-1', loaded: 'exp-0', listed: 3 })).toBe(false)
    // loaded: show the run
    expect(pendingRunReady({ experimentId: 'exp-1', loaded: 'exp-1', listed: 3 })).toBe(true)
    // no experiment at all: nothing will be loaded, show the run at once
    expect(pendingRunReady({ experimentId: null, loaded: null, listed: 0 })).toBe(true)
  })

  it('shows the run at once when what it waits for failed to load (Phase 6 review m5)', () => {
    // the experiment list failed: no experiment will be chosen from it
    expect(pendingRunReady({ experimentId: null, loaded: null, listed: undefined, failed: true })).toBe(true)
    // the experiment being opened failed to load: its design will not replace the run
    expect(pendingRunReady({ experimentId: 'exp-1', loaded: null, listed: 3, failed: true })).toBe(true)
    // not failed: still waiting
    expect(pendingRunReady({ experimentId: 'exp-1', loaded: null, listed: 3, failed: false })).toBe(false)
  })
})

describe('saved versions, drafts and conflicts', () => {
  const saved = config()
  it('loads, refreshes or reports a version saved elsewhere', () => {
    const detail = { experiment_id: 'exp-1', sha256: 'b', config: { ...saved, notes: 'theirs' } }
    expect(onDetail({ experimentId: null, sha256: null, dirty: false, working: null }, detail)).toBe('load')
    expect(onDetail({ experimentId: 'exp-1', sha256: 'b', dirty: true, working: saved }, detail)).toBe('none')
    expect(onDetail({ experimentId: 'exp-1', sha256: 'a', dirty: false, working: saved }, detail)).toBe('refresh')
    expect(onDetail({ experimentId: 'exp-1', sha256: 'a', dirty: true, working: { ...saved, notes: 'mine' } }, detail)).toBe('conflict')
    expect(onDetail({ experimentId: 'exp-1', sha256: 'a', dirty: true, working: { ...saved, notes: 'theirs' } }, detail)).toBe('refresh')
  })

  it('offers a draft only when it holds other edits', () => {
    const draft = { experiment_id: 'exp-1', base_modified_utc: saved.modified_utc, config: { ...saved, modified_utc: 'x' }, updated_at: 't', revision: 1 }
    expect(recoverable(draft as never, saved)).toBe(false)
    expect(recoverable({ ...draft, config: { ...saved, notes: 'edit' } } as never, saved)).toBe(true)
    expect(recoverable(null, saved)).toBe(false)
  })

  it('counts the changes of a structured difference', () => {
    const d: Difference = {
      fields: { 'radio.noise_figure_db': [9, 7] },
      stations: { added: ['S2'], removed: [], changed: { S1: { tx_power_dbm: [46, 40], 'carriers.lte_1800.enabled': [true, false] } }, order: null },
      carriers: { added: [], removed: ['x'], changed: {}, order: [['a', 'b'], ['b', 'a']] },
    }
    expect(changes(d)).toBe(6)
    expect(changes(null)).toBe(0)
  })
})

describe('result state (which result the Studio shows)', () => {
  const base: ResultInput = { enabledStations: 1, selectedCarriers: 2, valid: true, running: false, transmitting: true, current: false, previous: false, pending: false }
  it('follows the legacy workspace order', () => {
    expect(resultState({ ...base, enabledStations: 0 })).toBe('empty')
    expect(resultState({ ...base, selectedCarriers: 0 })).toBe('no_carrier')
    expect(resultState({ ...base, valid: false, current: true })).toBe('invalid')
    expect(resultState({ ...base, running: true, current: true })).toBe('running')
    expect(resultState({ ...base, transmitting: false })).toBe('no_transmitter')
    expect(resultState({ ...base, current: true })).toBe('current')
    expect(resultState({ ...base, previous: true })).toBe('stale')
    expect(resultState(base)).toBe('not_simulated')
    expect(resultState({ ...base, pending: true })).toBe('checking')
    expect(resultState({ ...base, pending: true, previous: true })).toBe('stale')
  })
})

describe('issue texts', () => {
  it('word an issue from its code and values, else keep the core diagnostic', () => {
    const t = (k: string, v?: Record<string, unknown>) => `${k}|${JSON.stringify(v)}`
    const te = (k: string) => k === 'studio.issues.spacing'
    const out = issueText(t, te, { code: 'spacing', message: 'x', station: 'S1', carrier: null, values: { distance_m: 10.0000001, min_spacing_m: 150 } })
    expect(out).toContain('"distance_m":"10"')
    expect(out).toContain('"min_spacing_m":"150"')
    expect(issueText(t, te, { code: 'unknown', message: 'core text', station: null, carrier: null, values: {} })).toBe('core text')
    expect(short(0.123456)).toBe('0.123')
    expect(short(3.25)).toBe('3.3')
  })
})
