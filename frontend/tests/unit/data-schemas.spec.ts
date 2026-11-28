import { describe, expect, it } from 'vitest'

import { acceptedStations, archivePlanSchema, formatOf, stationImportSchema } from '@/features/data/schemas'

const station = (id: string) => ({
  station_id: id, x: -177.9, y: -131.2, antenna_height_m: 58, mount: 'rooftop', tx_power_dbm: 46, pattern: 'tr38901',
  sectors: 3, azimuth_deg: 0, downtilt_deg: 10, building_id: 'way/1', roof_height_m: 55,
})
const preview = (rows: unknown[], accepted: number, refused: number) => ({
  format: 'csv', experiment_id: 'e', rows, accepted, refused, template: {}, note: 'n',
})
const placed = (i: number, id: string) => ({ index: i, name: `r${i}`, code: null, message: '', values: {}, station: station(id), lon: 44.4, lat: 33.3 })
const refused = (i: number, code: string) => ({ index: i, name: `r${i}`, code, message: 'm', values: {}, station: null, lon: null, lat: null })

describe('station import answers are validated with Zod', () => {
  it('accepts a consistent answer and keeps the recorded station keys', () => {
    const p = stationImportSchema.parse(preview([placed(1, 'S2'), refused(2, 'monument')], 1, 1))
    expect(acceptedStations(p)).toHaveLength(1)
    expect(acceptedStations(p)[0]!.roof_height_m).toBe(55)            // loose: other recorded keys stay
  })

  it('refuses counts that do not match, rows both placed and refused, and repeated station ids', () => {
    expect(() => stationImportSchema.parse(preview([placed(1, 'S2')], 2, 0))).toThrow()
    expect(() => stationImportSchema.parse(preview([{ ...placed(1, 'S2'), code: 'duplicate' }], 1, 0))).toThrow()
    expect(() => stationImportSchema.parse(preview([placed(1, 'S2'), placed(2, 'S2')], 2, 0))).toThrow()
    expect(() => stationImportSchema.parse(preview([{ ...placed(1, 'S2'), station: { ...station('S2'), mount: 'tower' } }], 1, 0))).toThrow()
    expect(() => stationImportSchema.parse({ ...preview([], 0, 0), format: 'shp' })).toThrow()
  })

  it('guesses the format from the file name', () => {
    expect([formatOf('a.CSV'), formatOf('b.geojson'), formatOf('c.json'), formatOf('d.kml'), formatOf('e.kmz')]).toEqual(['csv', 'geojson', 'geojson', 'kml', null])
  })
})

describe('archive plans are validated with Zod', () => {
  const plan = { sha256: 'a'.repeat(64), bytes: 10, area: 'x', created_utc: null, commit: 'abc', runs: [{ run_id: 'r' }], experiments: [], write: 1, skip: 0, conflicts: [], observations_new: 0, excluded: [] }
  it('accepts a plan and refuses a malformed checksum or a conflict without its reason', () => {
    expect(archivePlanSchema.parse(plan).runs[0]!.run_id).toBe('r')
    expect(() => archivePlanSchema.parse({ ...plan, sha256: 'xyz' })).toThrow()
    expect(() => archivePlanSchema.parse({ ...plan, conflicts: [{ item: 'a' }] })).toThrow()
  })
})
