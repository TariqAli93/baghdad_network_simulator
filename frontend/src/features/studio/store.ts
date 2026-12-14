/**
 * Simulation Studio client state: the working copy of an experiment configuration (exactly what
 * bns.app.experiments stores), the saved version it started from, the selection, the active tool and undo/redo
 * (A1). Server data (validation, trace status, evaluations, runs, grids) stays in Vue Query and the design
 * composable; nothing scientific is computed here.
 *
 * Saving goes through PUT /experiments/{id} (lifecycle.ts) with the saved version's modified_utc and SHA-256, so an
 * experiment changed elsewhere is never overwritten silently. "Unsaved" is a real comparison of the working copy
 * with the saved configuration (the workspace's signature: everything but the creation and modification times; a
 * station without its own carriers is the same with the key absent or null).
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef, toRaw } from 'vue'

import type { MapTool } from '@/features/map/StudioMap.vue'

export interface StationCarrierRecord {
  carrier_id: string
  tx_power_dbm: number
  pattern: string
  sectors: number
  azimuth_deg: number
  downtilt_deg: number
  enabled: boolean
}

/** bns.app.workspace.Station as an experiment stores it */
export interface StationRecord {
  station_id: string
  x: number
  y: number
  antenna_height_m: number
  mount: string
  tx_power_dbm: number
  pattern: string
  sectors: number
  azimuth_deg: number
  downtilt_deg: number
  building_id: string | null
  roof_height_m: number | null
  height_category: string | null
  meets_site_rule: boolean | null
  enabled: boolean
  origin: string
  antenna_position: string
  source_run: string | null
  /** null: every selected carrier with the station's values; else exactly these (an empty list: none) */
  carriers: StationCarrierRecord[] | null
}

/** a carrier dict of bns.app.carriers (plus the experiment's selected/added flags) */
export interface CarrierRecord {
  id: string
  label?: string
  frequency_hz: number
  bandwidth_hz: number
  status?: string
  preset: string
  custom?: boolean
  gas?: string
  selected?: boolean
  added?: boolean
  [key: string]: unknown
}

export interface RadioValues {
  coverage_threshold: number
  interference_activity: number
  noise_figure_db: number
  rain_rate_mm_h: number
  /** optional received-power coverage threshold (dBm); null or absent = not set (no research-baseline value) */
  rx_power_threshold_dbm?: number | null
}

/** bns.app.experiments.Experiment */
export interface ExperimentConfig {
  experiment_id: string
  name: string
  area: string
  variant: string
  profile: string
  cell_size_m: number
  rays_per_site: number
  backend: string
  rx_height_m: number
  radio: RadioValues
  carriers: CarrierRecord[]
  stations: StationRecord[]
  template: Record<string, unknown>
  created_utc: string
  modified_utc: string
  origin: Record<string, unknown>
  notes: string
  schema: number
  [key: string]: unknown
}

export interface SavedVersion {
  config: ExperimentConfig
  sha256: string
}

/** the version a write names as its base (the server answers 409 when the file is no longer that version) */
export interface WriteBase {
  modified_utc: string
  sha256: string
}

const LIMIT = 200
/** tools another screen can open in the Studio: automatic planning (results drawer), station distribution (network) */
export type StudioRequest = 'autoplan' | 'distribute'

export type StationField = 'tx_power_dbm' | 'sectors' | 'azimuth_deg' | 'downtilt_deg'

/**
 * A deep copy of plain data that may hold Vue reactive proxies (structuredClone refuses proxies). Keeps NaN
 * (a missing recorded value), which a JSON round trip would turn into null.
 */
export function clone<T>(value: T): T {
  const raw = toRaw(value) as unknown
  if (Array.isArray(raw)) return raw.map((x) => clone(x)) as T
  if (raw !== null && typeof raw === 'object') {
    return Object.fromEntries(Object.entries(raw as Record<string, unknown>).map(([k, v]) => [k, clone(v)])) as T
  }
  return raw as T
}

/** JSON with sorted keys (a canonical text for comparisons) */
export function canonical(value: unknown): string {
  const raw = toRaw(value) as unknown
  if (Array.isArray(raw)) return `[${raw.map(canonical).join(',')}]`
  if (raw !== null && typeof raw === 'object') {
    const o = raw as Record<string, unknown>
    return `{${Object.keys(o).filter((k) => o[k] !== undefined).sort().map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`).join(',')}}`
  }
  return JSON.stringify(raw ?? null)
}

/** the workspace's signature of a configuration (app/views/workspace.py: signature) */
export function signature(config: ExperimentConfig | null): string {
  if (!config) return ''
  const rest: Partial<ExperimentConfig> = clone(config)
  delete rest.created_utc
  delete rest.modified_utc
  rest.stations = (rest.stations ?? []).map((s) => {
    const { carriers, ...other } = s
    return (carriers === null || carriers === undefined ? other : { ...other, carriers }) as StationRecord
  })
  return canonical(rest)
}

/**
 * A copy in the form the core saves (every station with its carriers key: older files omit it, which means null,
 * the same signature).
 */
export function normalized(config: ExperimentConfig): ExperimentConfig {
  const c = clone(config)
  c.stations = (c.stations ?? []).map((s) => ({ ...s, carriers: s.carriers ?? null }))
  return c
}

export function positionKey(x: number, y: number): string {
  return `${x.toFixed(6)},${y.toFixed(6)}`
}

/**
 * The station as it transmits on a carrier, for drawing and listing (bns.app.workspace.on_carrier, the same
 * selection of stored values; nothing derived): null when switched off or not on that carrier.
 */
export function onCarrier(s: StationRecord, carrierId: string): Omit<StationCarrierRecord, 'carrier_id' | 'enabled'> | null {
  if (!s.enabled) return null
  if (s.carriers == null) return { tx_power_dbm: s.tx_power_dbm, pattern: s.pattern, sectors: s.sectors, azimuth_deg: s.azimuth_deg, downtilt_deg: s.downtilt_deg }
  const e = s.carriers.find((c) => c.carrier_id === carrierId && c.enabled)
  return e ? { tx_power_dbm: e.tx_power_dbm, pattern: e.pattern, sectors: e.sectors, azimuth_deg: e.azimuth_deg, downtilt_deg: e.downtilt_deg } : null
}

/**
 * A carrier given to a station (bns.app.workspace.new_carrier): the values of its first own carrier that is on,
 * else the station's values. A copy of stored values, nothing computed.
 */
export function newCarrier(s: StationRecord, carrierId: string, enabled = true): StationCarrierRecord {
  const first = (s.carriers ?? []).find((c) => c.enabled)
  const v = first ?? s
  return { carrier_id: carrierId, tx_power_dbm: v.tx_power_dbm, pattern: v.pattern, sectors: v.sectors, azimuth_deg: v.azimuth_deg, downtilt_deg: v.downtilt_deg, enabled }
}

/** a value of a station for every carrier it uses (its own values, or each of its own carriers) */
export function setStationValue(s: StationRecord, field: StationField, value: number): void {
  const v = field === 'azimuth_deg' ? ((value % 360) + 360) % 360 : value
  if (s.carriers == null) s[field] = v
  else for (const c of s.carriers) c[field] = v
}

export const useStudioStore = defineStore('studio', () => {
  const experimentId = ref<string | null>(null)
  const saved = shallowRef<SavedVersion | null>(null)
  const config = ref<ExperimentConfig | null>(null)
  /**
   * The base of the working copy when it is not the saved version: edits restored from a draft that started from an
   * older version. A save then names that older version, so the server answers 409 with the difference instead of
   * silently reverting what was saved since.
   */
  const restoredBase = shallowRef<WriteBase | null>(null)
  const past = shallowRef<ExperimentConfig[]>([])
  const future = shallowRef<ExperimentConfig[]>([])
  /** selected stations in selection order (the last one is the primary selection) */
  const selected = ref<string[]>([])
  const selectedBuilding = ref<string | null>(null)
  const inspectAt = ref<{ lon: number; lat: number } | null>(null)
  const tool = ref<MapTool>('select')
  const carrier = ref<string | null>(null)
  const layer = ref<string>('sinr_db')
  const view3d = ref(false)
  const fill = ref<'plain' | 'height' | 'category'>('plain')
  const rasterOpacity = ref(0.85)
  /** colour range of result layers: the layer's fixed range (comparable between runs) or this result's range */
  const rangeMode = ref<'fixed' | 'run'>('fixed')
  const showSectors = ref(true)
  const showCandidates = ref(false)
  /** results of the working design (evaluated) or of a saved run chosen in the results drawer */
  const view = ref<'design' | 'run'>('design')
  const runId = ref<string | null>(null)
  /** the line-of-sight profile (A11): the station it starts at, the picked point (null: being picked on the map) */
  const profile = ref<{ stationId: string; point: { lon: number; lat: number } | null } | null>(null)
  /** points of the distribution suggestion (U5) drawn on the map as a preview, never as stations */
  const planPreview = ref<{ lon: number; lat: number; kind: 'station' | 'unplaced' | 'candidate'; id: string | null }[]>([])
  /** a tool another screen asked the Studio to open (Network Planning's toolbar): automatic planning in the results
   * drawer, or the station distribution in the network panel; the component that opens it clears the request */
  const request = ref<StudioRequest | null>(null)
  /** WGS84 positions of scene points, from the server (detail, validation, placement) */
  const positions = ref<Record<string, [number, number]>>({})

  const savedSignature = computed(() => signature(saved.value?.config ?? null))
  const writeBase = computed<WriteBase | null>(() => restoredBase.value ?? (saved.value ? { modified_utc: saved.value.config.modified_utc, sha256: saved.value.sha256 } : null))
  const dirty = computed(() => !!config.value && !!saved.value && signature(config.value) !== savedSignature.value)
  const stations = computed(() => config.value?.stations ?? [])
  const primary = computed(() => selected.value.at(-1) ?? null)
  const selection = computed(() => stations.value.filter((s) => selected.value.includes(s.station_id)))
  const selectedCarriers = computed(() => (config.value?.carriers ?? []).filter((c) => c.selected !== false))

  function position(s: Pick<StationRecord, 'x' | 'y'>): [number, number] | null {
    return positions.value[positionKey(s.x, s.y)] ?? null
  }

  function remember(list: { x: number; y: number; lon: number | null; lat: number | null }[]): void {
    const next = { ...positions.value }
    let changed = false
    for (const p of list) {
      if (p.lon === null || p.lat === null) continue
      const k = positionKey(p.x, p.y)
      if (next[k]?.[0] !== p.lon || next[k]?.[1] !== p.lat) {
        next[k] = [p.lon, p.lat]
        changed = true
      }
    }
    if (changed) positions.value = next
  }

  /** show a saved experiment (or a recovered draft over it) as the working copy */
  function load(version: SavedVersion, working?: ExperimentConfig): void {
    experimentId.value = version.config.experiment_id
    restoredBase.value = null
    saved.value = { config: normalized(version.config), sha256: version.sha256 }
    config.value = normalized(working ?? version.config)
    past.value = []
    future.value = []
    selected.value = []
    selectedBuilding.value = null
    inspectAt.value = null
    view.value = 'design'
    runId.value = null
    profile.value = null
    planPreview.value = []
  }

  /** after a save: the saved version moves on; the working copy keeps edits made while the request ran */
  function markSaved(version: SavedVersion, sent: ExperimentConfig): void {
    const unchanged = config.value && signature(config.value) === signature(sent)
    restoredBase.value = null
    saved.value = { config: normalized(version.config), sha256: version.sha256 }
    if (unchanged || !config.value) config.value = normalized(version.config)
    else config.value = { ...config.value, modified_utc: version.config.modified_utc, created_utc: version.config.created_utc }
  }

  /** every edit goes through here, so it can be undone */
  function edit(change: (draft: ExperimentConfig) => void): void {
    if (!config.value) return
    const before = clone(config.value)
    const draft = clone(config.value)
    change(draft)
    if (canonical(draft) === canonical(before)) return
    past.value = [...past.value.slice(-LIMIT + 1), before]
    future.value = []
    config.value = draft
    const ids = new Set(draft.stations.map((s) => s.station_id))
    selected.value = selected.value.filter((id) => ids.has(id))
  }

  function undo(): void {
    const prev = past.value.at(-1)
    if (!prev || !config.value) return
    future.value = [clone(config.value), ...future.value]
    past.value = past.value.slice(0, -1)
    config.value = prev
  }

  function redo(): void {
    const next = future.value[0]
    if (!next || !config.value) return
    past.value = [...past.value, clone(config.value)]
    future.value = future.value.slice(1)
    config.value = next
  }

  /** back to the saved configuration (undoable) */
  function revert(): void {
    const s = saved.value
    if (!s) return
    edit((d) => Object.assign(d, clone(s.config)))
  }

  /**
   * Select a station: alone (plain click), toggled in the selection (Ctrl/Cmd), or a range in list order from the
   * primary selection (Shift).
   */
  function select(id: string | null, mode: 'replace' | 'toggle' | 'range' = 'replace'): void {
    selectedBuilding.value = null
    inspectAt.value = null
    if (id === null) {
      selected.value = []
      return
    }
    if (mode === 'toggle') {
      selected.value = selected.value.includes(id) ? selected.value.filter((x) => x !== id) : [...selected.value, id]
      return
    }
    if (mode === 'range' && primary.value) {
      const order = stations.value.map((s) => s.station_id)
      const a = order.indexOf(primary.value)
      const b = order.indexOf(id)
      if (a >= 0 && b >= 0) {
        const span = order.slice(Math.min(a, b), Math.max(a, b) + 1)
        selected.value = [...selected.value.filter((x) => !span.includes(x)), ...(a <= b ? span : span.reverse())]
        return
      }
    }
    selected.value = [id]
  }

  /** change every selected station (one undo step) */
  function editSelected(change: (s: StationRecord, draft: ExperimentConfig) => void): void {
    const ids = new Set(selected.value)
    edit((d) => d.stations.filter((s) => ids.has(s.station_id)).forEach((s) => change(s, d)))
  }

  function removeSelected(): void {
    const ids = new Set(selected.value)
    edit((d) => (d.stations = d.stations.filter((s) => !ids.has(s.station_id))))
    selected.value = []
  }

  function remove(id: string): void {
    edit((d) => (d.stations = d.stations.filter((s) => s.station_id !== id)))
    selected.value = selected.value.filter((x) => x !== id)
  }

  return {
    experimentId,
    saved,
    config,
    restoredBase,
    writeBase,
    past,
    future,
    selected,
    selectedBuilding,
    inspectAt,
    tool,
    carrier,
    layer,
    view3d,
    fill,
    rasterOpacity,
    rangeMode,
    showSectors,
    showCandidates,
    view,
    runId,
    profile,
    planPreview,
    request,
    positions,
    dirty,
    stations,
    primary,
    selection,
    selectedCarriers,
    position,
    remember,
    load,
    markSaved,
    edit,
    undo,
    redo,
    revert,
    select,
    editSelected,
    removeSelected,
    remove,
  }
})
