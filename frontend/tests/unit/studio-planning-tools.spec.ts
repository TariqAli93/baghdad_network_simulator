import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { applyStations } from '@/features/studio/actions'
import { signature, useStudioStore, type ExperimentConfig, type StationRecord } from '@/features/studio/store'

const station = (id: string, origin = 'manual') => ({ station_id: id, x: 1, y: 2, antenna_height_m: 30, mount: 'rooftop', origin, carriers: null, enabled: true }) as unknown as StationRecord
const config = (ids: string[]) =>
  ({ experiment_id: 'e', name: 'A', stations: ids.map((id) => station(id)), carriers: [], radio: {}, modified_utc: 't', created_utc: 't' }) as unknown as ExperimentConfig

describe('distributed stations added to the design (U5)', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('adds the suggestion as one edit that a single undo removes', () => {
    const studio = useStudioStore()
    studio.load({ config: config(['S1']), sha256: 'x' })
    const sent = signature(studio.config)
    const out = applyStations(studio, sent, [station('S2', 'plan'), station('S3', 'plan')])
    expect(out).toEqual({ ok: true, stations: expect.any(Array), added: ['S2', 'S3'] })
    expect(studio.stations.map((s) => s.station_id)).toEqual(['S1', 'S2', 'S3'])
    expect(studio.past).toHaveLength(1)                               // one undo step
    studio.undo()
    expect(studio.stations.map((s) => s.station_id)).toEqual(['S1'])
    expect(studio.dirty).toBe(false)
  })

  it('refuses a suggestion computed for an older design and changes nothing', () => {
    const studio = useStudioStore()
    studio.load({ config: config(['S1']), sha256: 'x' })
    const sent = signature(studio.config)
    studio.edit((d) => (d.name = 'edited meanwhile'))
    const before = studio.past.length
    expect(applyStations(studio, sent, [station('S2', 'plan')])).toEqual({ ok: false, reason: 'outdated' })
    expect(studio.stations.map((s) => s.station_id)).toEqual(['S1'])
    expect(studio.past).toHaveLength(before)                          // no edit was made
  })
})
