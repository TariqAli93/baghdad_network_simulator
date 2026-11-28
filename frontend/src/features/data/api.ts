/**
 * Uploads of the data screen. Multipart requests go through the shared client with a FormData body and no
 * Content-Type of their own (the browser sets it with its boundary); answers of imports are parsed with Zod.
 */
import { request } from '@/api/http'
import { archivePlanSchema, stationImportSchema, type ArchivePlan, type StationFormat, type StationImport } from '@/features/data/schemas'
import type { ArchiveImport } from '@/api/generated/model'

const BASE = '/api/v1/data'

export async function previewStations(experimentId: string, file: File, format: StationFormat, config?: object | null): Promise<StationImport> {
  const data = new FormData()
  data.append('file', file, file.name)
  data.append('experiment_id', experimentId)
  data.append('format', format)
  if (config) data.append('config', JSON.stringify(config))
  const raw = await request<unknown>({ url: `${BASE}/station-import/preview`, method: 'POST', data })
  return stationImportSchema.parse(raw)
}

export async function inspectArchive(file: File): Promise<ArchivePlan> {
  const data = new FormData()
  data.append('file', file, file.name)
  return archivePlanSchema.parse(await request<unknown>({ url: `${BASE}/archives/inspect`, method: 'POST', data }))
}

export function importArchive(file: File): Promise<ArchiveImport> {
  const data = new FormData()
  data.append('file', file, file.name)
  return request<ArchiveImport>({ url: `${BASE}/archives/import`, method: 'POST', data })
}
