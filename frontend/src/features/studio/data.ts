/**
 * Server data of the Simulation Studio, shared by its panels through the Vue Query cache (one request per
 * resource however many panels read it). Runs and their grids are immutable: never refetched.
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, watch, type Ref } from 'vue'

import { useListBuildings, useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { useGetExperiment, useListExperiments } from '@/api/generated/experiments/experiments'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import { useGetRun, useListRuns } from '@/api/generated/runs/runs'
import type { GridMeta, StationDerived } from '@/api/generated/model'
import { api } from '@/api/http'
import { clone, useStudioStore, type WorkingStation } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

export function useStudioData() {
  const ui = useUiStore()
  const studio = useStudioStore()

  const areas = useListStudyAreas({ query: { staleTime: 5 * 60_000 } })
  const area = computed(() => {
    const list = areas.data.value ?? []
    return list.find((a) => a.name === ui.activeProject) ?? list.find((a) => a.role === 'study district') ?? list[0] ?? null
  })

  const experiments = useListExperiments()
  const areaExperiments = computed(() => (experiments.data.value ?? []).filter((e) => e.area === area.value?.name))
  watch(
    areaExperiments,
    (list) => {
      if (!list.length) return
      if (!studio.experimentId || !list.some((e) => e.experiment_id === studio.experimentId)) {
        studio.experimentId = (list.find((e) => e.experiment_id === 'demo-research-baseline-network') ?? list[0]!).experiment_id
      }
    },
    { immediate: true },
  )
  const experimentId = computed(() => studio.experimentId ?? '')
  const experiment = useGetExperiment(experimentId, { query: { enabled: computed(() => !!studio.experimentId) } })
  const config = computed(() => (experiment.data.value?.config ?? {}) as Record<string, unknown>)
  const variant = computed(() => String(config.value.variant ?? area.value?.primary_variant ?? ''))

  const buildings = useListBuildings(
    computed(() => area.value?.name ?? ''),
    variant,
    { query: { enabled: computed(() => !!area.value && !!variant.value), ...FOREVER } },
  )
  const presentation = useGetPresentation({ query: FOREVER })
  const technologies = useListTechnologies({ query: FOREVER })

  const runs = useListRuns({ query: { staleTime: 15_000 } })
  const experimentRuns = computed(() => {
    const ids = new Set(experiment.data.value?.run_ids ?? [])
    return (runs.data.value ?? []).filter((r) => ids.has(r.run_id) && !r.invalid)
  })
  const runId = computed(() => studio.runId && experimentRuns.value.some((r) => r.run_id === studio.runId) ? studio.runId : experimentRuns.value[0]?.run_id ?? '')
  const run = useGetRun(runId, { query: { enabled: computed(() => !!runId.value), ...FOREVER } })

  // the experiment's stations become the working copy the map edits
  watch(
    () => experiment.data.value,
    (detail) => {
      if (!detail) return
      const raw = (detail.config.stations ?? []) as Record<string, unknown>[]
      // a station without a position (its area is no longer configured) cannot be drawn: left out of the map
      studio.load(detail.experiment_id, detail.stations.filter((s) => s.lon !== null && s.lat !== null).map((s) => working(s, raw.find((r) => r.station_id === s.station_id) ?? {})))
    },
    { immediate: true },
  )

  const carriers = computed(() => experiment.data.value?.carriers ?? [])
  const selectedCarriers = computed(() => carriers.value.filter((c) => c.selected))
  watch(
    [selectedCarriers, () => run.data.value],
    () => {
      const ids = selectedCarriers.value.map((c) => c.id)
      if (!studio.carrier || !ids.includes(studio.carrier)) studio.carrier = ids[0] ?? null
    },
    { immediate: true },
  )
  const runCarrier = computed(() => run.data.value?.carriers.find((c) => c.id === studio.carrier) ?? null)

  return {
    areas,
    area,
    experiments,
    areaExperiments,
    experiment,
    config,
    variant,
    buildings,
    presentation,
    technologies,
    runs,
    experimentRuns,
    runId,
    run,
    carriers,
    selectedCarriers,
    runCarrier,
  }
}

/** a recorded number; NaN (shown as "—") when the record lacks it: never a made-up value */
function num(v: unknown, fallback = Number.NaN): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback
}

function working(s: StationDerived, raw: Record<string, unknown>): WorkingStation {
  const values = {
    tx_power_dbm: num(raw.tx_power_dbm),
    pattern: String(raw.pattern ?? ''),
    sectors: num(raw.sectors),
    azimuth_deg: num(raw.azimuth_deg),
    downtilt_deg: num(raw.downtilt_deg),
  }
  return {
    station_id: s.station_id,
    lon: s.lon as number,
    lat: s.lat as number,
    enabled: s.enabled,
    mount: String(raw.mount ?? ''),
    antenna_height_m: num(raw.antenna_height_m),
    building_id: (raw.building_id as string | null) ?? null,
    carriers_mode: s.carriers_mode === 'explicit' ? 'explicit' : 'all',
    values,
    carriers: s.on_carriers.map((c) => ({
      carrier_id: c.carrier_id,
      enabled: c.transmitting,
      tx_power_dbm: num(c.tx_power_dbm, values.tx_power_dbm),
      pattern: String(c.pattern ?? values.pattern),
      sectors: num(c.sectors, values.sectors),
      azimuth_deg: num(c.azimuth_deg, values.azimuth_deg),
      downtilt_deg: num(c.downtilt_deg, values.downtilt_deg),
    })),
    origin: String(raw.origin ?? ''),
    record: clone(raw),
  }
}

/** A run's result grid: metadata plus the recorded Float32 cells (indoor cells NaN: masked by the backend). */
export function useGrid(runId: Ref<string>, carrier: Ref<string | null>, layer: Ref<string | null>) {
  const enabled = computed(() => !!runId.value && !!carrier.value && !!layer.value)
  return useQuery({
    queryKey: ['grid', runId, carrier, layer],
    enabled,
    ...FOREVER,
    queryFn: async ({ signal }) => {
      const base = `/api/v1/runs/${encodeURIComponent(runId.value)}/grids/${encodeURIComponent(carrier.value!)}/${encodeURIComponent(layer.value!)}`
      const [meta, bin] = await Promise.all([
        api.get<GridMeta>(`${base}/meta`, { masked: true }, signal),
        api.binary(`${base}?masked=true`, signal),
      ])
      if (bin.data.byteLength !== meta.bytes) throw new Error(`grid size ${bin.data.byteLength} ≠ ${meta.bytes}`)
      return { meta, values: new Float32Array(bin.data) }
    },
  })
}

/**
 * Grid cell under a map position, from the grid's WGS84 corners (top-left, top-right, bottom-right, bottom-left).
 * Display lookup only (the grid is ~1 km: the corner frame is affine to well under a millimetre).
 */
export function cellAt(meta: GridMeta, lon: number, lat: number): { index: number; row: number; col: number; outline: [number, number][] } | null {
  const [tl, tr, , bl] = meta.corners_wgs84 as [number, number][]
  if (!tl || !tr || !bl) return null
  const ex = [tr[0] - tl[0], tr[1] - tl[1]]
  const ey = [bl[0] - tl[0], bl[1] - tl[1]]
  const det = ex[0]! * ey[1]! - ex[1]! * ey[0]!
  const dx = lon - tl[0]
  const dy = lat - tl[1]
  const u = (dx * ey[1]! - dy * ey[0]!) / det
  const v = (ex[0]! * dy - ex[1]! * dx) / det
  const [ny, nx] = meta.shape as [number, number]
  if (u < 0 || u >= 1 || v < 0 || v >= 1) return null
  const col = Math.floor(u * nx)
  const rowFromNorth = Math.floor(v * ny)
  const row = ny - 1 - rowFromNorth
  const at = (a: number, b: number): [number, number] => [tl[0] + ex[0]! * (a / nx) + ey[0]! * (b / ny), tl[1] + ex[1]! * (a / nx) + ey[1]! * (b / ny)]
  const outline = [at(col, rowFromNorth), at(col + 1, rowFromNorth), at(col + 1, rowFromNorth + 1), at(col, rowFromNorth + 1), at(col, rowFromNorth)]
  return { index: row * nx + col, row, col, outline }
}
