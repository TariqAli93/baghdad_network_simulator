import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { reactive } from 'vue'

import { clone, useStudioStore, type WorkingStation } from '@/features/studio/store'

function station(id: string): WorkingStation {
  return {
    station_id: id,
    lon: 44.4,
    lat: 33.3,
    enabled: true,
    mount: 'rooftop',
    antenna_height_m: 21,
    building_id: 'way/1',
    carriers_mode: 'explicit',
    values: { tx_power_dbm: 46, pattern: 'tr38901', sectors: 3, azimuth_deg: 0, downtilt_deg: Number.NaN },
    carriers: [{ carrier_id: 'lte_1800', enabled: true, tx_power_dbm: 40, pattern: 'tr38901', sectors: 3, azimuth_deg: 15, downtilt_deg: 4 }],
    origin: 'site rule',
    // as it arrives from the server cache: reactive, with nested arrays
    record: reactive({ station_id: id, carriers: [{ carrier_id: 'lte_1800' }] }),
  }
}

describe('studio working copy', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('clones reactive data and keeps NaN (a missing recorded value)', () => {
    const c = clone(reactive({ a: [reactive({ b: Number.NaN })] }))
    expect(Number.isNaN(c.a[0]!.b)).toBe(true)
    expect(() => structuredClone(c)).not.toThrow()
  })

  it('edits, undoes and redoes stations that carry reactive records', () => {
    const s = useStudioStore()
    s.load('exp', [station('BS-01'), station('BS-02')])
    s.edit((d) => (d[0]!.carriers[0]!.enabled = false))
    expect(s.edited).toBe(true)
    expect(s.stations[0]!.carriers[0]!.enabled).toBe(false)
    s.undo()
    expect(s.stations[0]!.carriers[0]!.enabled).toBe(true)
    expect(s.edited).toBe(false)
    s.redo()
    expect(s.stations[0]!.carriers[0]!.enabled).toBe(false)
    s.remove('BS-02')
    expect(s.stations.map((x) => x.station_id)).toEqual(['BS-01'])
    s.revert()
    expect(s.stations).toHaveLength(2)
  })
})
