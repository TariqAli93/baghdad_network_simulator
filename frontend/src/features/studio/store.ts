/**
 * Simulation Studio client state: the working copy of an experiment's stations, the selection, the active
 * tool and undo/redo (A1). Server data (experiments, runs, grids) stays in Vue Query.
 *
 * Phase 1 prototype: edits change only this working copy (shown as "edited in this browser"); they are not
 * saved and do not change any result. Placing and moving go through the core (placement.ts); saving and
 * re-tracing come with the API of Phase 3.
 */
import { defineStore } from 'pinia'
import { computed, ref, shallowRef, toRaw } from 'vue'

import type { MapTool } from '@/features/map/StudioMap.vue'

export interface CarrierValues {
  carrier_id: string
  enabled: boolean
  tx_power_dbm: number
  pattern: string
  sectors: number
  azimuth_deg: number
  downtilt_deg: number
}

/** A station of the working copy: the experiment's fields plus its geographic position for the map. */
export interface WorkingStation {
  station_id: string
  lon: number
  lat: number
  enabled: boolean
  mount: string
  antenna_height_m: number
  building_id: string | null
  /** "all": every selected experiment carrier with the station's values; "explicit": only `carriers` */
  carriers_mode: 'all' | 'explicit'
  /** the station's own values (used for every carrier in mode "all") */
  values: Omit<CarrierValues, 'carrier_id' | 'enabled'>
  carriers: CarrierValues[]
  origin: string
  /** the station as bns.app.workspace.Station stores it (sent back to the core to move it) */
  record: Record<string, unknown>
  added?: boolean
}

const LIMIT = 200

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

export const useStudioStore = defineStore('studio', () => {
  const experimentId = ref<string | null>(null)
  const original = shallowRef<WorkingStation[]>([])
  const stations = ref<WorkingStation[]>([])
  const past = shallowRef<WorkingStation[][]>([])
  const future = shallowRef<WorkingStation[][]>([])
  const selected = ref<string | null>(null)
  const selectedBuilding = ref<string | null>(null)
  const inspectAt = ref<{ lon: number; lat: number } | null>(null)
  const tool = ref<MapTool>('select')
  const carrier = ref<string | null>(null)
  const layer = ref<string>('sinr_db')
  const view3d = ref(false)
  const fill = ref<'plain' | 'height' | 'category'>('plain')
  const rasterOpacity = ref(0.85)
  /** colour range of result layers: the layer's fixed range (comparable between runs) or this run's recorded range */
  const rangeMode = ref<'fixed' | 'run'>('fixed')
  const showSectors = ref(true)
  const showCandidates = ref(false)
  const runId = ref<string | null>(null)

  const edited = computed(() => JSON.stringify(stations.value) !== JSON.stringify(original.value))
  const selection = computed(() => stations.value.find((s) => s.station_id === selected.value) ?? null)

  function load(id: string, list: WorkingStation[]): void {
    if (experimentId.value === id && original.value === list) return
    experimentId.value = id
    original.value = list
    stations.value = clone(list)
    past.value = []
    future.value = []
    selected.value = null
    selectedBuilding.value = null
    inspectAt.value = null
  }

  /** every edit goes through here, so it can be undone */
  function edit(change: (draft: WorkingStation[]) => void): void {
    const before = clone(stations.value)
    const draft = clone(stations.value)
    change(draft)
    if (JSON.stringify(draft) === JSON.stringify(before)) return
    past.value = [...past.value.slice(-LIMIT + 1), before]
    future.value = []
    stations.value = draft
  }

  function undo(): void {
    const prev = past.value.at(-1)
    if (!prev) return
    future.value = [clone(stations.value), ...future.value]
    past.value = past.value.slice(0, -1)
    stations.value = prev
  }

  function redo(): void {
    const next = future.value[0]
    if (!next) return
    past.value = [...past.value, clone(stations.value)]
    future.value = future.value.slice(1)
    stations.value = next
  }

  function revert(): void {
    edit((d) => d.splice(0, d.length, ...clone(original.value)))
  }

  function remove(id: string): void {
    edit((d) => {
      const i = d.findIndex((x) => x.station_id === id)
      if (i >= 0) d.splice(i, 1)
    })
    if (selected.value === id) selected.value = null
  }

  return {
    experimentId,
    stations,
    original,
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
    runId,
    edited,
    selection,
    load,
    edit,
    undo,
    redo,
    revert,
    remove,
  }
})
