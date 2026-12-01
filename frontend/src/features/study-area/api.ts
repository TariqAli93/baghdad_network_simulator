/**
 * The Study Area screen's writes and the reads that go with them (backend/bns_studio/api/areas.py, phase 3):
 * proposal and creation of an area, its OpenStreetMap snapshot (file import or Overpass download), scene builds,
 * building observations, the worklist and "apply observations".
 *
 * Typed from the backend's response models and called through the studio's one HTTP client (CSRF token,
 * structured errors, cancellation). Query keys sit under ['api', 'v1', 'study-areas', ...] like the generated
 * client's, so the event stream's `dataset` topic invalidates them (src/api/events.ts).
 */
import type { CircleInput, GeoJsonPolygon, PolygonInput, RectangleInput } from '@/api/generated/model'
import { request } from '@/api/http'

const BASE = '/api/v1/study-areas'
const enc = encodeURIComponent

export type ShapeInput = PolygonInput | CircleInput | RectangleInput

export interface AreaIssue {
  code: string
  message: string
  details: Record<string, unknown>
}

export interface RectangleOut {
  center_lat: number
  center_lon: number
  width_m: number
  height_m: number
  area_m2: number
  area_km2: number
}

export interface AreaLimits {
  min_side_m: number
  max_side_m: number
  max_km2: number
  proposed_min_km2: number
  measured_km2: number
  margin_min_m: number
  margin_max_m: number
  configured_margin_m: number
  source: string
}

export interface AreaProposal {
  name: string | null
  kind: string
  margin_m: number
  valid: boolean
  rectangle: RectangleOut | null
  outline: GeoJsonPolygon | null
  outline_area_m2: number | null
  receiver_box: GeoJsonPolygon | null
  clip_box: GeoJsonPolygon | null
  errors: AreaIssue[]
  warnings: AreaIssue[]
  limits: AreaLimits
}

export interface AreaRequest {
  name?: string | null
  shape: ShapeInput
  margin_m: number
  description?: string
}

export interface AreaCreated {
  name: string
  created_utc: string
  kind: string
  rectangle: RectangleOut
  margin_m: number
  description: string
  warnings: AreaIssue[]
  config: Record<string, unknown>
}

export interface SnapshotInfo {
  name: string
  sha256: string | null
  bytes: number
  source: Record<string, unknown>
  fetched_utc: string | null
  imported_utc: string | null
  osm_base_utc: string | null
  licence: string | null
  bbox_south_west_north_east?: number[] | null
  extent?: { elements: number; buildings: number; bounds_west_south_east_north: number[] | null; height_tag?: number; levels_only?: number; missing_heights?: number; height_tag_warnings?: number } | null
  warnings?: AreaIssue[]
}

export interface SnapshotCandidate {
  name: string
  sha256: string
  fetched_utc: string
  licence: string
  bbox_south_west_north_east: number[]
}

export interface DownloadStatus {
  phase: 'idle' | 'downloading' | 'validating' | 'saving' | 'cancelling'
  bytes: number
}

export type OsmFormat = 'overpass_json' | 'osm_xml'
export type BuildState = 'queued' | 'running' | 'completed' | 'failed' | 'interrupted' | 'cancelled'

export interface Build {
  id: string
  area: string
  origin: string
  variant: string
  built_variant: string | null
  options: {
    height_model: string | null
    seed: number | null
    height_datasets: string[]
    add_footprints: string[]
    observations: string | null
    observations_sha256: string | null
    observation_count: number
  }
  command: string[]
  state: BuildState
  fingerprint?: string | null
  reused?: boolean
  created_utc: string
  started_utc: string | null
  finished_utc: string | null
  exit_code: number | null
  seconds: number | null
  error: string | null
  /** how a build that a stopped server left running was settled */
  note?: string | null
  database_import: { state: string; resumed?: boolean; migration_id?: string | null; error?: string | null } | null
  log_tail: string[]
}

export interface BuildOptions {
  area: string
  default_seed: number
  snapshot: SnapshotInfo | null
  height_models: { name: string; kind: string; approved: boolean; rationale: string; synthetic: boolean }[]
  height_datasets: { key: string; name: string; licence: string | null; available: boolean }[]
  footprint_datasets: { key: string; name: string; licence: string | null; available: boolean }[]
  worklist_required: boolean
  running: Build | null
}

export interface BuildRequest {
  versioned?: boolean
  force_new?: boolean
  include_observations?: boolean
  height_model?: string | null
  seed?: number | null
  height_datasets?: string[]
  add_footprints?: string[]
}

export type MethodClass = 'measured' | 'documented' | 'storey_count' | 'visual_estimate'
export const METHOD_CLASSES: MethodClass[] = ['measured', 'documented', 'storey_count', 'visual_estimate']

/** the values of an observation as the user enters them */
export interface ObservationValues {
  method_class: MethodClass
  height_m: number | null
  storeys: number | null
  uncertainty_m: number | null
  /** how the height was obtained, in words (instrument, drawing, count) */
  method: string
  source: string
  note: string
  observer: string
  observed_at: string | null
}

export interface Observation extends ObservationValues {
  id: string
  area: string
  building_id: string
  priority: string | null
  status: string
  category: string | null
  resulting_height_m: number | null
  created_at: string
  revision: number
  photo_artifact_id: string | null
}

export interface WorklistItem {
  building_id: string
  priority: string | null
  map_no: number | null
  why: string
  accepted: string[]
  current_height_m: number | null
  current_category: string | null
  current_source: string | null
  state: 'done' | 'insufficient' | 'missing'
  observation_id: string | null
}

export interface Worklist {
  area: string
  configured: boolean
  worklist: string | null
  required_priorities: string[]
  method_requirements: Record<string, string[]>
  preferred: Record<string, string[]>
  stage: string | null
  listed: number
  observed: number
  missing: number
  insufficient: number
  items: WorklistItem[]
}

// ------------------------------------------------------------------ query keys (prefix of the generated ones)
export const keys = {
  areas: () => ['api', 'v1', 'study-areas'] as const,
  snapshot: (area: string) => ['api', 'v1', 'study-areas', area, 'snapshot'] as const,
  buildOptions: (area: string) => ['api', 'v1', 'study-areas', area, 'build-options'] as const,
  builds: (area: string) => ['api', 'v1', 'study-areas', 'builds', area] as const,
  build: (id: string) => ['api', 'v1', 'study-areas', 'builds', 'one', id] as const,
  observations: (area: string) => ['api', 'v1', 'study-areas', area, 'observations'] as const,
  worklist: (area: string) => ['api', 'v1', 'study-areas', area, 'worklist'] as const,
}

// ------------------------------------------------------------------ calls
export const areaApi = {
  propose: (body: AreaRequest, signal?: AbortSignal) => request<AreaProposal>({ url: `${BASE}/proposal`, method: 'POST', data: body, signal }),
  /** copied_from: the study area whose boundary is copied unchanged (the server checks it and records it) */
  create: (body: AreaRequest & { name: string; display_name?: string | null; copied_from?: string | null; project_id?: string | null }) => request<AreaCreated>({ url: BASE, method: 'POST', data: body }),
  snapshot: (area: string, signal?: AbortSignal) => request<SnapshotInfo>({ url: `${BASE}/${enc(area)}/snapshot`, method: 'GET', signal }),
  upload(area: string, file: File, format: OsmFormat): Promise<SnapshotInfo> {
    const data = new FormData()
    data.append('file', file, file.name)
    return request<SnapshotInfo>({ url: `${BASE}/${enc(area)}/snapshots`, method: 'POST', params: { format }, data })
  },
  fetch: (area: string) => request<SnapshotInfo>({ url: `${BASE}/${enc(area)}/snapshots/fetch`, method: 'POST', data: { confirm: true } }),
  downloadStatus: (area: string, signal?: AbortSignal) => request<DownloadStatus>({ url: `${BASE}/${enc(area)}/snapshots/fetch`, method: 'GET', signal }),
  cancelDownload: (area: string) => request<DownloadStatus>({ url: `${BASE}/${enc(area)}/snapshots/fetch`, method: 'DELETE' }),
  compatibleSnapshots: (area: string, signal?: AbortSignal) => request<SnapshotCandidate[]>({ url: `${BASE}/${enc(area)}/snapshots/compatible`, method: 'GET', signal }),
  reuseSnapshot: (area: string, source: string) => request<SnapshotInfo>({ url: `${BASE}/${enc(area)}/snapshots/reuse`, method: 'POST', data: { source } }),
  buildOptions: (area: string, signal?: AbortSignal) => request<BuildOptions>({ url: `${BASE}/${enc(area)}/build-options`, method: 'GET', signal }),
  cancelBuild: (id: string) => request<Build>({ url: `${BASE}/builds/${enc(id)}/cancel`, method: 'POST' }),
  startBuild: (area: string, body: BuildRequest) => request<Build>({ url: `${BASE}/${enc(area)}/builds`, method: 'POST', data: body }),
  builds: (area: string, signal?: AbortSignal) => request<Build[]>({ url: `${BASE}/builds`, method: 'GET', params: { area, limit: 10 }, signal }),
  build: (id: string, signal?: AbortSignal) => request<Build>({ url: `${BASE}/builds/${enc(id)}`, method: 'GET', params: { tail: 30 }, signal }),
  observations: (area: string, signal?: AbortSignal) => request<Observation[]>({ url: `${BASE}/${enc(area)}/observations`, method: 'GET', signal }),
  createObservation: (area: string, body: ObservationValues & { building_id: string; variant: string }) =>
    request<Observation>({ url: `${BASE}/${enc(area)}/observations`, method: 'POST', data: body }),
  updateObservation: (area: string, id: string, body: ObservationValues & { revision: number }) =>
    request<Observation>({ url: `${BASE}/${enc(area)}/observations/${enc(id)}`, method: 'PUT', data: body }),
  deleteObservation: (area: string, id: string, revision: number) =>
    request<void>({ url: `${BASE}/${enc(area)}/observations/${enc(id)}`, method: 'DELETE', params: { revision } }),
  attachPhoto(area: string, id: string, revision: number, file: File): Promise<Observation> {
    const data = new FormData()
    data.append('file', file, file.name)
    data.append('revision', String(revision))
    return request<Observation>({ url: `${BASE}/${enc(area)}/observations/${enc(id)}/photo`, method: 'POST', data })
  },
  detachPhoto: (area: string, id: string, revision: number) =>
    request<Observation>({ url: `${BASE}/${enc(area)}/observations/${enc(id)}/photo`, method: 'DELETE', params: { revision } }),
  worklist: (area: string, signal?: AbortSignal) => request<Worklist>({ url: `${BASE}/${enc(area)}/worklist`, method: 'GET', signal }),
  apply: (area: string, baseVariant: string) => request<Build>({ url: `${BASE}/${enc(area)}/observations/apply`, method: 'POST', data: { base_variant: baseVariant, versioned: true } }),
}

/** the values of an observation, without its identity (what an edit sends and an undo restores) */
export function valuesOf(o: ObservationValues): ObservationValues {
  return {
    method_class: o.method_class,
    height_m: o.height_m ?? null,
    storeys: o.storeys ?? null,
    uncertainty_m: o.uncertainty_m ?? null,
    method: o.method ?? '',
    source: o.source ?? '',
    note: o.note ?? '',
    observer: o.observer ?? '',
    observed_at: o.observed_at ?? null,
  }
}

export function isActive(state: BuildState | undefined | null): boolean {
  return state === 'queued' || state === 'running'
}
