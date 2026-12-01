/**
 * Zod schemas of the import answers (the brief asks for Zod on imports): the parsed station file and the archive
 * import plan are validated before the interface shows or applies anything. A response that does not match is an
 * error, never partly used.
 */
import { z } from 'zod'

export const STATION_FORMATS = ['csv', 'geojson', 'kml'] as const
export type StationFormat = (typeof STATION_FORMATS)[number]

/** a station as bns.app.workspace.Station serialises it (asdict); other recorded keys are kept */
export const stationSchema = z.looseObject({
  station_id: z.string().min(1),
  x: z.number(),
  y: z.number(),
  antenna_height_m: z.number().positive(),
  mount: z.enum(['rooftop', 'hypothetical']),
  tx_power_dbm: z.number(),
  pattern: z.string(),
  sectors: z.number().int().positive(),
  azimuth_deg: z.number(),
  downtilt_deg: z.number(),
  building_id: z.string().nullable(),
})

export const importRowSchema = z.object({
  index: z.number().int().positive(),
  name: z.string(),
  code: z.string().nullable(),
  message: z.string(),
  values: z.record(z.string(), z.unknown()),
  station: stationSchema.nullable(),
  lon: z.number().nullable(),
  lat: z.number().nullable(),
})

export const stationImportSchema = z
  .object({
    format: z.enum(STATION_FORMATS),
    experiment_id: z.string(),
    rows: z.array(importRowSchema),
    accepted: z.number().int().nonnegative(),
    refused: z.number().int().nonnegative(),
    template: z.record(z.string(), z.unknown()),
    note: z.string(),
  })
  .refine((p) => p.accepted + p.refused === p.rows.length, { message: 'counts differ from the rows' })
  .refine((p) => p.rows.every((r) => (r.station === null) === (r.code !== null)), { message: 'a row is both placed and refused' })
  .refine((p) => new Set(p.rows.filter((r) => r.station).map((r) => r.station!.station_id)).size === p.accepted, {
    message: 'two accepted rows share a station id',
  })

export type StationImport = z.infer<typeof stationImportSchema>

export const archivePlanSchema = z.object({
  schema_version: z.number().optional(),
  areas: z.array(z.string()).optional(),
  compatibility: z.array(z.string()).optional(),
  sha256: z.string().regex(/^[0-9a-f]{64}$/),
  bytes: z.number().int().nonnegative(),
  area: z.string(),
  created_utc: z.string().nullable(),
  commit: z.string().nullable(),
  runs: z.array(z.looseObject({ run_id: z.string() })),
  experiments: z.array(z.looseObject({ experiment_id: z.string() })),
  write: z.number().int().nonnegative(),
  skip: z.number().int().nonnegative(),
  // code: what the item conflicts with (bns_studio.services.archive.CONFLICT_CODES), translated; reason: recorded English
  conflicts: z.array(z.looseObject({ item: z.string(), reason: z.string(), code: z.string().optional() })),
  observations_new: z.number().int().nonnegative(),
  excluded: z.array(z.record(z.string(), z.unknown())),
})
export type ArchivePlan = z.infer<typeof archivePlanSchema>

/** the station file format from its name; null when the extension says nothing */
export function formatOf(name: string): StationFormat | null {
  const ext = name.toLowerCase().split('.').pop() ?? ''
  if (ext === 'csv' || ext === 'txt') return 'csv'
  if (ext === 'geojson' || ext === 'json') return 'geojson'
  if (ext === 'kml') return 'kml'
  return null
}

/** the stations of the accepted rows, in file order (what the Studio applies as one edit) */
export function acceptedStations(p: StationImport): Record<string, unknown>[] {
  return p.rows.filter((r) => r.station !== null).map((r) => r.station as Record<string, unknown>)
}
