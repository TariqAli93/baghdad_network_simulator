/**
 * Server data of the Simulation Studio, shared by its panels through the Vue Query cache (one request per
 * resource however many panels read it). Runs and their grids are immutable: never refetched. An evaluation's grids
 * are named by the SHA-256 of their inputs: immutable as well.
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, watch, type Ref } from 'vue'

import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import { useGetExperiment } from '@/api/generated/experiments/experiments'
import type { ExperimentDetail, GridMeta } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import { useListBuildings } from '@/api/generated/study-areas/study-areas'
import { api, ApiError } from '@/api/http'
import { perfMark } from '@/lib/perf'
import { signature, useStudioStore, type ExperimentConfig } from '@/features/studio/store'
import { useProjectAreas, useProjectExperiments, useProjectRuns } from '@/features/projects/scope'
import { builtPrimary } from '@/features/study-area/variants'
import { useUiStore } from '@/stores/ui'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

/** the saved version changed elsewhere (another tab, the Streamlit workspace) while this copy has unsaved edits */
export const changedElsewhere = ref<ExperimentDetail | null>(null)

/** the open experiment was deleted elsewhere while this tab holds unsaved edits (kept; "Save as" keeps them) */
export const deletedElsewhere = ref(false)

/** an experiment that disappeared: an edited working copy is kept, an unedited one closes (pure: unit-tested) */
export function onMissing(dirty: boolean): 'keep' | 'close' {
  return dirty ? 'keep' : 'close'
}

/** what the open experiment's detail means for the working copy (pure: unit-tested) */
export function onDetail(
  current: { experimentId: string | null; sha256: string | null; dirty: boolean; working: ExperimentConfig | null },
  detail: { experiment_id: string; sha256: string; config: ExperimentConfig },
): 'load' | 'none' | 'refresh' | 'conflict' {
  if (current.experimentId !== detail.experiment_id || !current.working) return 'load'
  if (current.sha256 === detail.sha256) return 'none'
  if (!current.dirty) return 'refresh'
  return signature(current.working) === signature(detail.config) ? 'refresh' : 'conflict'
}

/**
 * Whether a saved run asked for by the address (/studio?run=…, Projects › View) can be shown now. Loading an experiment
 * shows its design, so the run waits until the experiment being opened (or about to be chosen from a list still
 * loading) has loaded; with no experiment at all, or when what it waits for failed to load (`failed`: the list, or the
 * experiment being opened), it is shown at once. Pure: unit-tested.
 */
export function pendingRunReady(o: { experimentId: string | null; loaded: string | null; listed: number | undefined; failed?: boolean }): boolean {
  if (o.failed) return true
  if (o.experimentId) return o.loaded === o.experimentId
  return o.listed === 0
}

const LAST = 'bns-studio.experiment'

/** the experiment open in this tab, kept across a reload (a convenience: never required) */
function remembered(): string | null {
  try {
    return sessionStorage.getItem(LAST)
  } catch {
    return null
  }
}

function remember(id: string): void {
  try {
    sessionStorage.setItem(LAST, id)
  } catch {
    /* storage unavailable: the default experiment opens */
  }
}

export function useStudioData() {
  const ui = useUiStore()
  const studio = useStudioStore()

  // the open project's areas only (features/projects/scope.ts); the area is the open experiment's or the one the user
  // chose in the project, never a default
  const areas = useProjectAreas()
  const area = computed(() => {
    const list = areas.data.value ?? []
    const name = studio.config?.area
    return list.find((a) => a.name === name) ?? list.find((a) => a.name === ui.activeArea) ?? null
  })

  const experiments = useProjectExperiments()
  const areaExperiments = computed(() => (experiments.data.value ?? []).filter((e) => e.area === area.value?.name))
  // an experiment is chosen only when none is open (a list fetched before a new experiment was saved must not
  // replace it); one deleted elsewhere is noticed by its detail answering 404 below
  watch(
    [() => experiments.data.value, () => studio.experimentId],
    ([list]) => {
      if (!list?.length) return
      if (!studio.experimentId) {
        const last = remembered()
        const mine = list.filter((e) => e.area === area.value?.name)
        // the user's last experiment, else the first of the chosen area; nothing outside the open project
        const pick = mine.find((e) => e.experiment_id === last) ?? mine[0]
        if (pick) studio.experimentId = pick.experiment_id
      }
    },
    { immediate: true },
  )
  watch(() => studio.experimentId, (id) => id && remember(id))
  const experimentId = computed(() => studio.experimentId ?? '')
  const experiment = useGetExperiment(experimentId, { query: { enabled: computed(() => !!studio.experimentId), retry: false } })
  watch(
    () => experiment.error.value,
    (e) => {
      if (!(e instanceof ApiError) || e.status !== 404 || studio.experimentId !== experimentId.value) return
      // deleted elsewhere (another tab, the Streamlit workspace): unsaved edits are kept and can be saved as a new
      // experiment; an unedited copy simply closes
      if (onMissing(studio.dirty) === 'keep') deletedElsewhere.value = true
      else {
        studio.experimentId = null
        studio.saved = null
        studio.config = null
      }
    },
  )
  watch(() => studio.experimentId, () => (deletedElsewhere.value = false))
  const config = computed(() => studio.config)
  // the area's default dataset only once its scene is built (variants are the built scenes)
  const primary = computed(() => {
    const a = area.value
    const chosen = a ? ui.sceneVersions[JSON.stringify([ui.projectId, a.name])] : null
    return chosen && a?.variants.includes(chosen) ? chosen : builtPrimary(a) || a?.variants[0] || ''
  })
  const variant = computed(() => String(studio.config?.variant ?? primary.value))

  // the saved experiment becomes the working copy; a version saved elsewhere replaces an unedited copy and is
  // reported over an edited one (the save then answers 409 with the difference)
  watch(
    () => experiment.data.value,
    (detail) => {
      if (!detail || detail.experiment_id !== studio.experimentId) return
      const cfg = detail.config as unknown as ExperimentConfig
      if (cfg.area !== ui.activeArea) {
        if (studio.dirty) return
        studio.experimentId = null
        studio.saved = null
        studio.config = null
        return
      }
      const raw = cfg.stations ?? []
      studio.remember(detail.stations.map((s) => ({ x: raw.find((r) => r.station_id === s.station_id)?.x ?? Number.NaN, y: raw.find((r) => r.station_id === s.station_id)?.y ?? Number.NaN, lon: s.lon, lat: s.lat })))
      const what = onDetail({ experimentId: studio.saved ? studio.saved.config.experiment_id : null, sha256: studio.saved?.sha256 ?? null, dirty: studio.dirty, working: studio.config }, { experiment_id: detail.experiment_id, sha256: detail.sha256, config: cfg })
      if (what === 'load') {
        changedElsewhere.value = null
        studio.load({ config: cfg, sha256: detail.sha256 })
      } else if (what === 'refresh') {
        changedElsewhere.value = null
        studio.markSaved({ config: cfg, sha256: detail.sha256 }, studio.dirty ? cfg : (studio.config as ExperimentConfig))
      } else if (what === 'conflict') changedElsewhere.value = detail
    },
    { immediate: true },
  )

  const buildings = useListBuildings(
    computed(() => area.value?.name ?? ''),
    variant,
    { query: { enabled: computed(() => !!area.value && !!variant.value), ...FOREVER } },
  )
  const presentation = useGetPresentation({ query: FOREVER })
  const technologies = useListTechnologies({ query: FOREVER })

  const runs = useProjectRuns()
  const experimentRuns = computed(() => {
    const ids = new Set(experiment.data.value?.run_ids ?? [])
    return (runs.data.value ?? []).filter((r) => ids.has(r.run_id) && !r.invalid)
  })
  /** a saved run chosen elsewhere (Projects: View) that is not of the open experiment: shown with its own stations */
  const foreignRun = computed(() => (studio.view === 'run' && !!studio.runId && !experimentRuns.value.some((r) => r.run_id === studio.runId) && (runs.data.value ?? []).some((r) => r.run_id === studio.runId) ? studio.runId : null))
  const runId = computed(() => foreignRun.value ?? (studio.runId && experimentRuns.value.some((r) => r.run_id === studio.runId) ? studio.runId : (experimentRuns.value[0]?.run_id ?? '')))
  /** the runs the results drawer offers: this experiment's, and a foreign one being shown */
  const viewedRuns = computed(() => [...experimentRuns.value, ...(runs.data.value ?? []).filter((r) => r.run_id === foreignRun.value)])
  const run = useGetRun(runId, { query: { enabled: computed(() => !!runId.value), ...FOREVER } })

  const carriers = computed(() => studio.config?.carriers ?? [])
  const selectedCarriers = computed(() => studio.selectedCarriers)
  watch(
    selectedCarriers,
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
    builtPrimary: primary,
    buildings,
    presentation,
    technologies,
    runs,
    experimentRuns,
    foreignRun,
    viewedRuns,
    runId,
    run,
    carriers,
    selectedCarriers,
    runCarrier,
  }
}

/** where a grid comes from: a saved run's recorded arrays, or an evaluation from the path-gain cache */
export type GridSource = { kind: 'run'; id: string } | { kind: 'evaluation'; id: string }

export function gridUrl(source: GridSource, carrier: string, layer: string): string {
  return source.kind === 'run'
    ? `/api/v1/runs/${encodeURIComponent(source.id)}/grids/${encodeURIComponent(carrier)}/${encodeURIComponent(layer)}`
    : `/api/v1/experiments/evaluations/${encodeURIComponent(source.id)}/grids/${encodeURIComponent(layer)}`
}

/**
 * A result grid: metadata plus the Float32 cells (indoor cells NaN: masked by the backend). `source`: a grid source,
 * or a run id (other screens show saved runs only).
 */
export function useGrid(source: Ref<GridSource | string | null>, carrier: Ref<string | null>, layer: Ref<string | null>) {
  const src = computed<GridSource | null>(() => (typeof source.value === 'string' ? (source.value ? { kind: 'run', id: source.value } : null) : source.value))
  const enabled = computed(() => !!src.value && !!carrier.value && !!layer.value)
  return useQuery({
    queryKey: ['grid', computed(() => src.value?.kind), computed(() => src.value?.id), carrier, layer],
    enabled,
    ...FOREVER,
    retry: false,
    queryFn: async ({ signal }) => {
      const base = gridUrl(src.value!, carrier.value!, layer.value!)
      perfMark('grid-start', { base })
      const [meta, bin] = await Promise.all([api.get<GridMeta>(`${base}/meta`, { masked: true }, signal), api.binary(`${base}?masked=true`, signal)])
      perfMark('grid-loaded', { base, bytes: bin.data.byteLength, shape: meta.shape })
      if (bin.data.byteLength !== meta.bytes) throw new Error(`grid size ${bin.data.byteLength} ≠ ${meta.bytes}`)
      const values = new Float32Array(bin.data)
      perfMark('grid-decoded', { base })
      return { meta, values }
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
