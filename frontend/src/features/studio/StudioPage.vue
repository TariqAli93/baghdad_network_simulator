<script setup lang="ts">
/**
 * The Simulation Studio in Atlas (docs/web-studio/design-system.md; phase7-direction-b.md): the map runs edge to edge
 * and the work happens on floating sheets anchored 12 px off its edges — the command sheet (the workflow rail Area →
 * Stations → Carriers → Simulate → Results with Simulate, then the current stage's actions), the stage sheet at the
 * reading start, the results sheet at the bottom, the legend (the map's view control) at the free map's start corner,
 * the map controls at the end edge, and the selection's card beside the station or pinned to the end edge. Every sheet
 * folds into a pill. The experiment itself is in the top bar (ExperimentBar), cursor and distance in the status line.
 *
 * Wiring only: the working copy, its validation, results, lifecycle and placement are the studio's stores and
 * composables (store.ts, design.ts, lifecycle.ts, data.ts, actions.ts, placement.ts); nothing scientific is computed
 * here. Results as you edit are evaluated by the backend from the path-gain cache; Simulate queues a job; progress and
 * the finished run arrive through the event stream.
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { BarChart3, Box, CircleDot, Compass, Copy, Crosshair, Map as MapIcon, Maximize2, Minus, MousePointer2, Move, Play, Plus, RadioTower, Antenna, Ruler, Save, Square, TowerControl, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useTheme } from 'vuetify'

import { onStreamEvent } from '@/api/events'
import { listRuleRoofs } from '@/api/generated/experiments/experiments'
import { getListJobsQueryKey, useListJobs } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Sheet from '@/components/Sheet.vue'
import StateBlock from '@/components/StateBlock.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import StudioMap, { type BearingHandle, type MapTool, type StationMarker } from '@/features/map/StudioMap.vue'
import { PREVIEW_LAYERS, usePreview, type DragPosition, type PreviewConfig, type PreviewLayer } from '@/features/preview/preview'
import { useDesignActions } from '@/features/studio/actions'
import '@/features/studio/atlasTexts'
import BuildingCard from '@/features/studio/cards/BuildingCard.vue'
import BulkCard from '@/features/studio/cards/BulkCard.vue'
import CellCard from '@/features/studio/cards/CellCard.vue'
import StationCard from '@/features/studio/cards/StationCard.vue'
import ConflictDialog from '@/features/studio/ConflictDialog.vue'
import { cellAt, pendingRunReady, useGrid, useStudioData, type GridSource } from '@/features/studio/data'
import { ACTIVE_JOB, provideDesign } from '@/features/studio/design'
import ExperimentBar from '@/features/studio/ExperimentBar.vue'
import FirstRunOffer from '@/features/studio/FirstRunOffer.vue'
import LegendCard from '@/features/studio/LegendCard.vue'
import { provideLifecycle } from '@/features/studio/lifecycle'
import { usePointOverlay, type OverlayPoint } from '@/features/studio/overlay'
import { usePlacement } from '@/features/studio/placement'
import ResultsSheet from '@/features/studio/ResultsSheet.vue'
import AreaSheet from '@/features/studio/sheets/AreaSheet.vue'
import CarriersSheet from '@/features/studio/sheets/CarriersSheet.vue'
import RunsSheet from '@/features/studio/sheets/RunsSheet.vue'
import SimulateSheet from '@/features/studio/sheets/SimulateSheet.vue'
import StationsSheet from '@/features/studio/sheets/StationsSheet.vue'
import SimulateDialog from '@/features/studio/SimulateDialog.vue'
import StageGuide from '@/features/studio/StageGuide.vue'
import StageRail from '@/features/studio/StageRail.vue'
import { GAP, mapInsets, nextStep, persistStudioLayout, sheetGeometry, STAGES, stageIssues, stageStates, useStudioLayout, type StageId } from '@/features/studio/stages'
import StageToolbar from '@/features/studio/StageToolbar.vue'
import StatusStack from '@/features/studio/StatusStack.vue'
import { onCarrier, useStudioStore } from '@/features/studio/store'
import { useStudioReasons } from '@/features/studio/useReasons'
import { hasScene } from '@/features/study-area/variants'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'
import { sheets } from '@/styles/tokens'

const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const layout = useStudioLayout()
persistStudioLayout()
const design = provideDesign()
const reasons = useStudioReasons(design)
const life = provideLifecycle()
const d = useStudioData()
const actions = useDesignActions()
const queryClient = useQueryClient()
const active = useScreenActive()
const route = useRoute()
const router = useRouter()
const theme = useTheme()

// /studio?run=<id>: show that saved run (from the Projects screen), also one that is not of the open experiment. It is
// applied once the experiment being opened has loaded (loading an experiment shows its design; pendingRunReady).
const pendingRun = ref<string | null>(null)
watch(
  () => route.query.run,
  (run) => {
    if (typeof run !== 'string' || !run) return
    pendingRun.value = run
    void router.replace({ query: { ...route.query, run: undefined } })
  },
  { immediate: true },
)
watch(
  [pendingRun, () => studio.saved?.config.experiment_id ?? null, () => d.experiments.data.value, () => (studio.experimentId ? d.experiment.isError.value : d.experiments.isError.value)] as const,
  ([run, loaded, list, failed]) => {
    if (!run || !pendingRunReady({ experimentId: studio.experimentId, loaded, listed: list?.length, failed })) return
    studio.runId = run
    studio.view = 'run'
    pendingRun.value = null
  },
  { immediate: true },
)

// tools another screen asked for (Network Planning): automatic planning in the results sheet; the distribution in the
// stations sheet (its sources panel opens it and clears the request)
watch(
  () => studio.request,
  (r) => {
    if (r === 'autoplan') {
      studio.request = null
      layout.resultsOpen = true
      layout.resultsView = 'autoplan'
    } else if (r === 'distribute') {
      layout.stage = 'stations'
      layout.stageOpen = true
    }
  },
  { immediate: true },
)
// the line-of-sight profile (A11) opened from a station: its view in the results sheet, the point picked on the map
watch(
  () => studio.profile?.stationId ?? null,
  (id) => {
    if (!id) return
    layout.resultsOpen = true
    layout.resultsView = 'profile'
  },
)

// ------------------------------------------------------------------ toast
const toast = ref<{ text: string; error?: boolean } | null>(null)
let toastTimer: ReturnType<typeof setTimeout> | null = null
watch(toast, (v) => {
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = v && !v.error ? setTimeout(() => (toast.value = null), 5000) : null
})

// ------------------------------------------------------------------ the experiment's newest job (event-driven list)
const jobs = useListJobs({ limit: 20 })
const job = computed<Job | null>(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId) ?? null)
const runningJob = computed(() => (job.value && ACTIVE_JOB.has(job.value.state) ? job.value : null))
const started = ref<string | null>(null)
const stopEvents = onStreamEvent((e) => {
  if (e.topic !== 'job' || e.type !== 'job.state') return
  const p = e.payload as { to?: string; output_run?: string | null; experiment_id?: string | null; error?: string | null }
  if (p.experiment_id !== studio.experimentId) return
  if (p.to === 'completed') {
    design.refresh() // the run's traces are cached now
    if (p.output_run && e.entity_id === started.value) {
      // show the run it wrote as soon as it is listed
      void queryClient.invalidateQueries({ queryKey: ['api', 'v1', 'runs'] })
      studio.runId = p.output_run
      studio.view = 'run'
      toast.value = { text: t('studio.run.completed', { run: p.output_run }) }
    }
  } else if (p.to === 'failed' && e.entity_id === started.value) toast.value = { text: t('studio.run.failed', { error: p.error ?? '' }), error: true }
  else if (p.to === 'cancelled' && e.entity_id === started.value) toast.value = { text: t('studio.run.cancelled') }
})
onBeforeUnmount(() => {
  stopEvents()
  if (toastTimer) clearTimeout(toastTimer)
})
const runDialog = ref(false)
function onStarted(j: Job, known: boolean): void {
  started.value = j.job_id
  toast.value = { text: known ? t('studio.run.already') : j.state === 'queued' ? t('studio.run.queued') : t('studio.run.started') }
  void queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
}

// ------------------------------------------------------------------ the shown result
const kind = computed(() => design.kind(runningJob.value))
const source = computed<GridSource | null>(() => {
  if (studio.view === 'run') return d.runId.value ? { kind: 'run', id: d.runId.value } : null
  return design.shown.value ? { kind: 'evaluation', id: design.shown.value.evaluation_id } : null
})
const stale = computed(() => studio.view === 'design' && !!design.shown.value && !design.current.value)
const layers = computed(() => (studio.view === 'run' ? (d.runCarrier.value?.layers ?? []) : (design.shown.value?.layers ?? [])))
const layerName = computed(() => (layers.value.includes(studio.layer) ? studio.layer : null))
const grid = useGrid(source, computed(() => studio.carrier), layerName)

// the approximate preview (TR 38.901 + footprint blockage, bns.analysis.approximate): on the map with its label only,
// never in the cards, the results sheet, metrics or comparisons
const previewOn = ref(false)
const dragging = ref<DragPosition | null>(null)
const showPreview = computed(() => previewOn.value && studio.view === 'design' && !!studio.config)
const previewLayer = computed<PreviewLayer>(() => ((PREVIEW_LAYERS as readonly string[]).includes(studio.layer) ? (studio.layer as PreviewLayer) : 'sinr_db'))
const preview = usePreview({
  config: () => studio.config as PreviewConfig | null,
  carrier: () => studio.carrier,
  layer: previewLayer,
  presentation: () => d.presentation.data.value,
  dragging,
  opacity: () => studio.rasterOpacity,
  enabled: showPreview,
})
const layerSpec = computed(() => d.presentation.data.value?.layers.find((l) => l.name === layerName.value || (layerName.value === 'serving_station' && l.name === 'serving_site')))
const scale = computed(() => (grid.data.value && d.presentation.data.value ? scaleFor(layerSpec.value, grid.data.value.meta, d.presentation.data.value, studio.rangeMode) : null))
const opacity = computed(() => (stale.value ? studio.rasterOpacity * 0.45 : studio.rasterOpacity))
const noPath = computed(() => d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3')
const raster = useRasterImage(computed(() => grid.data.value ?? null), scale, noPath, opacity)
const rasterLayer = computed(() => (raster.url.value && grid.data.value ? { url: raster.url.value, corners: grid.data.value.meta.corners_wgs84 as [number, number][], opacity: opacity.value } : null))
const mapRaster = computed(() => (showPreview.value ? preview.rasterLayer.value : rasterLayer.value))

// ------------------------------------------------------------------ stations on the map
const scenarioColor = computed(() => {
  const colors = (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return colors[c?.preset ?? c?.id ?? ''] ?? '#4146c8'
})
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
/** a saved run's own stations (its recorded positions; sector wedges only where the run recorded bearings) */
const runMarkers = computed<StationMarker[] | null>(() => {
  const r = d.run.data.value
  if (studio.view !== 'run' || !r || r.run_id !== d.runId.value) return null
  return r.stations.flatMap((s, i) => {
    if (s.lon == null || s.lat == null) return []
    const per = (s.carrier_antennas as Record<string, { sector_bearings_deg?: number[] | null }> | null)?.[studio.carrier ?? '']
    const recorded = s.carrier_antennas ? (per?.sector_bearings_deg ?? []) : (s.sector_bearings_deg ?? [])
    const sectors = studio.showSectors && s.in_run ? recorded.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: s.lon, lat: s.lat, enabled: s.in_run, hypothetical: s.mount === 'hypothetical', sectors, color: siteColors.value[i % siteColors.value.length]! }]
  })
})
const markers = computed<StationMarker[]>(() => {
  if (runMarkers.value) return runMarkers.value
  return studio.stations.flatMap((s, i) => {
    const p = studio.position(s)
    if (!p) return []
    const v = studio.carrier ? onCarrier(s, studio.carrier) : null
    // the sector bearings the core gives this station on the carrier (Station.bearings_deg, from the validation)
    const derived = design.validation.value?.stations.find((x) => x.station_id === s.station_id)
    const core = derived?.on_carriers.find((c) => c.carrier_id === studio.carrier)?.bearings_deg ?? []
    const sectors = v && studio.showSectors ? core.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: p[0], lat: p[1], enabled: !!v, hypothetical: s.mount !== 'rooftop', sectors, color: siteColors.value[i % siteColors.value.length]! }]
  })
})
const colorOf = (id: string) => siteColors.value[Math.max(0, studio.stations.findIndex((s) => s.station_id === id)) % siteColors.value.length]!

// ------------------------------------------------------------------ candidate roofs of the site rule (ws.rule_candidates)
const ruleRoofs = useQuery({
  queryKey: ['rule-roofs', computed(() => studio.config?.area), computed(() => studio.config?.variant), computed(() => studio.config?.profile), computed(() => studio.config?.rx_height_m)],
  enabled: computed(() => studio.showCandidates && !!studio.config),
  staleTime: 5 * 60_000,
  retry: false,
  queryFn: ({ signal }) => listRuleRoofs({ config: studio.config as never }, signal),
})
const candidates = computed(() =>
  studio.showCandidates ? (ruleRoofs.data.value?.candidates ?? []).flatMap((c) => (c.lon == null || c.lat == null ? [] : [{ id: c.building_id, lon: c.lon, lat: c.lat }])) : [],
)
/** the count in the toolbar: the listed candidates once shown, else the rule roofs of the design's check */
const candidateTotal = computed(() => ruleRoofs.data.value?.candidates.length ?? design.validation.value?.dataset?.rule_roofs ?? null)

// ------------------------------------------------------------------ the bearing handle (direct manipulation)
const liveBearing = ref<{ id: string; deg: number } | null>(null)
const handle = computed<BearingHandle | null>(() => {
  if (studio.view !== 'design' || studio.selected.length !== 1 || !studio.carrier || !studio.showSectors) return null
  const s = studio.selection[0]
  const p = s ? studio.position(s) : null
  const v = s ? onCarrier(s, studio.carrier) : null
  if (!s || !p || !v || v.pattern === 'iso') return null
  return { stationId: s.station_id, lon: p[0], lat: p[1], bearingDeg: v.azimuth_deg }
})
/** release (or a key) writes the sector-1 bearing: one undoable edit; a station with its own carriers through the core */
function onBearing(id: string, deg: number, final: boolean): void {
  if (!final) {
    liveBearing.value = { id, deg }
    return
  }
  liveBearing.value = null
  const s = studio.stations.find((x) => x.station_id === id)
  if (!s || !studio.carrier) return
  if (s.carriers == null)
    studio.edit((x) => {
      const y = x.stations.find((z) => z.station_id === id)
      if (y) y.azimuth_deg = deg
    })
  else void actions.stationCarrier(id, 'set', studio.carrier, 'azimuth_deg', deg)
}

// ------------------------------------------------------------------ inspection, placement, context menu
const mapRef = ref<InstanceType<typeof StudioMap> | null>(null)
const cursor = ref<{ lon: number; lat: number } | null>(null)
const measured = ref<number | null>(null)
const ctx = ref<{ lon: number; lat: number; x: number; y: number } | null>(null)
const cell = computed(() => (grid.data.value && studio.inspectAt ? cellAt(grid.data.value.meta, studio.inspectAt.lon, studio.inspectAt.lat) : null))
/** a map click names the building it hit just before the inspection of its point (StudioMap: building, then inspect) */
let clickedBuilding: string | null = null
function onBuilding(id: string | null): void {
  clickedBuilding = id
}
function onInspect(lon: number, lat: number): void {
  const building = clickedBuilding
  clickedBuilding = null
  // the line-of-sight profile (A11) waits for its point: this click picks it (the station stays selected)
  if (studio.profile && !studio.profile.point) {
    studio.profile = { ...studio.profile, point: { lon, lat } }
    return
  }
  studio.select(null)
  // a building clicked: its card; open ground: the grid cell's values
  if (building) studio.selectedBuilding = building
  else studio.inspectAt = { lon, lat }
}
// the preview layer: the distribution suggestion (U5) and the profile's picked point (A11), never stations
const overlayPoints = computed<OverlayPoint[]>(() => [
  ...studio.planPreview,
  ...(studio.profile?.point ? [{ ...studio.profile.point, kind: 'profile' as const, id: studio.profile.stationId }] : []),
])
const planCounts = computed(() =>
  studio.planPreview.length
    ? {
        station: studio.planPreview.filter((p) => p.kind === 'station').length,
        unplaced: studio.planPreview.filter((p) => p.kind === 'unplaced').length,
        candidate: studio.planPreview.filter((p) => p.kind === 'candidate').length,
      }
    : null,
)
usePointOverlay(
  () => mapRef.value?.map ?? null,
  overlayPoints,
  () => {
    const c = (theme.current.value.colors ?? {}) as Record<string, string>
    return { accent: c.warning ?? '#875200', muted: c['ink-3'] ?? '#5f6670', ink: c.ink ?? '#1a1e23' }
  },
)
const placement = usePlacement()
watch(raster.error, (e) => e && (toast.value = { text: `${t('studio.results.rasterFailed')} (${e})`, error: true }))
watch(placement.message, (m) => {
  if (m) toast.value = { text: m, error: true }
  placement.message.value = null
})
watch(life.message, (m) => {
  if (m) toast.value = { text: t(m.text, m.params ?? {}), error: m.error }
  life.message.value = null
})
async function onAdd(lon: number, lat: number): Promise<void> {
  if (await placement.add(lon, lat)) studio.tool = 'select'
}
async function onMoved(id: string, lon: number, lat: number): Promise<void> {
  dragging.value = null
  if (!(await placement.move(id, lon, lat))) mapRef.value?.syncMarkers()
}
/** keyboard alternatives to pointer-only map actions: act at the map centre */
function centre(): { lon: number; lat: number } | null {
  const c = mapRef.value?.map?.getCenter()
  return c ? { lon: c.lng, lat: c.lat } : null
}
function addCentre(): void {
  const c = centre()
  if (c) void onAdd(c.lon, c.lat)
}
function inspectCentre(): void {
  const c = centre()
  clickedBuilding = null
  if (c) onInspect(c.lon, c.lat)
}
function copyCoordinates(): void {
  if (ctx.value) void navigator.clipboard?.writeText(`${ctx.value.lat.toFixed(6)}, ${ctx.value.lon.toFixed(6)}`)
  ctx.value = null
}
function fit(): void {
  mapRef.value?.fitArea()
}

const canSimulate = computed(() => !reasons.simulate.value)
function simulate(): void {
  if (canSimulate.value) runDialog.value = true
}

// ------------------------------------------------------------------ stages
const states = computed(() =>
  stageStates({
    hasExperiment: !!studio.config,
    datasetChecked: !!design.validation.value?.dataset,
    areaErrors: design.errors.value.filter((e) => ['area_unknown', 'variant_unknown'].includes(e.code)).length,
    enabledStations: studio.stations.filter((s) => s.enabled).length,
    stationErrors: design.errors.value.filter((e) => !!e.station).length,
    selectedCarriers: studio.selectedCarriers.length,
    transmittingCarriers: (design.validation.value?.carriers ?? []).filter((c) => studio.selectedCarriers.some((x) => x.id === c.carrier_id) && c.transmitting_stations.length).length,
    carrierErrors: design.errors.value.filter((e) => !!e.carrier && !e.station).length,
    kind: kind.value,
    missing: design.traces.value?.all?.missing ?? null,
    jobs: design.traces.value?.all?.jobs ?? null,
    viewingRun: studio.view === 'run' && !!d.runId.value,
  }),
)
const issues = computed(() => stageIssues(design.errors.value))
/** the first stage with an error (where "fix the errors" leads); Stations when the errors name no stage */
const firstIssueStage = computed<StageId>(() => STAGES.find((id) => issues.value[id] > 0) ?? 'stations')
/** selected carriers on which no station transmits (the core's rule, from the validation): a run leaves them out */
const silentCarriers = computed(() => {
  const silent = new Set((design.validation.value?.carriers ?? []).filter((c) => !c.transmitting_stations.length).map((c) => c.carrier_id))
  return studio.selectedCarriers.filter((c) => silent.has(c.id)).map((c) => c.label ?? c.id)
})
const guide = computed(() =>
  nextStep(
    {
      hasExperiment: !!studio.config,
      datasetChecked: !!design.validation.value?.dataset,
      areaErrors: issues.value.area,
      enabledStations: studio.stations.filter((s) => s.enabled).length,
      stationErrors: issues.value.stations,
      selectedCarriers: studio.selectedCarriers.length,
      transmittingCarriers: studio.selectedCarriers.length - silentCarriers.value.length,
      carrierErrors: issues.value.carriers,
      otherErrors: issues.value.simulate,
      silentCarriers: silentCarriers.value,
      kind: kind.value,
      missing: design.traces.value?.all?.missing ?? null,
      jobs: design.traces.value?.all?.jobs ?? null,
      viewingRun: studio.view === 'run' && !!d.runId.value,
    },
    states.value,
  ),
)
/** the guide's button: open the stage it names (the results sheet too, for results) */
function openStage(id: StageId): void {
  layout.stage = id
  layout.stageOpen = true
  if (id === 'results') layout.resultsOpen = true
}
function goStage(id: StageId): void {
  if (layout.stage === id) layout.stageOpen = !layout.stageOpen
  else {
    layout.stage = id
    layout.stageOpen = true
  }
}
const stageIcons: Record<StageId, Component> = { area: MapIcon, stations: RadioTower, carriers: Antenna, simulate: Play, results: BarChart3 }
const stageMeta = computed(() => {
  switch (layout.stage) {
    case 'stations':
      return t('studio.stage.meta.stations', { on: studio.stations.filter((s) => s.enabled).length, n: studio.stations.length })
    case 'carriers':
      return t('studio.stage.meta.carriers', { on: studio.selectedCarriers.length, n: d.carriers.value.length })
    case 'simulate': {
      const all = design.traces.value?.all
      return all ? (all.missing ? t('studio.toolbar.toTrace', { n: all.missing }) : t('studio.toolbar.allCached')) : ''
    }
    case 'results':
      return t('studio.stage.meta.results', { n: d.viewedRuns.value.length })
    default:
      return d.area.value?.name ?? ''
  }
})

// ------------------------------------------------------------------ geometry: sheets on the map, the free map between them
const root = ref<HTMLElement | null>(null)
const box = ref({ w: 1600, h: 900 })
let resize: ResizeObserver | null = null
onMounted(() => {
  if (!root.value) return
  box.value = { w: root.value.clientWidth, h: root.value.clientHeight }
  if (typeof ResizeObserver !== 'undefined') {
    resize = new ResizeObserver(([entry]) => {
      if (entry) box.value = { w: entry.contentRect.width, h: entry.contentRect.height }
    })
    resize.observe(root.value)
  }
})
onBeforeUnmount(() => resize?.disconnect())
const rtl = computed(() => ui.lang === 'ar')
const single = computed(() => (studio.selection.length === 1 ? studio.selection[0]! : null))
const showBuilding = computed(() => !studio.selected.length && !!studio.selectedBuilding)
const showCell = computed(() => !studio.selected.length && !studio.selectedBuilding && !!studio.inspectAt && !!source.value && !!studio.carrier)
/** a pinned card is a full-height sheet at the end edge (the stage sheet's mirror); the results sheet runs beside it */
const pinned = computed(() => (layout.cardPinned && studio.selected.length > 0) || showCell.value || showBuilding.value)
const g = computed(() => sheetGeometry(layout, pinned.value))
const insets = computed(() => mapInsets(g.value, rtl.value))
const CARD = sheets.card.width
const px = (v: number) => `${v}px`
const stageStyle = computed(() => (layout.stageOpen ? { insetBlockStart: px(g.value.top), insetInlineStart: px(GAP), insetBlockEnd: px(GAP), inlineSize: px(layout.stageWidth) } : { insetBlockStart: px(g.value.top), insetInlineStart: px(GAP) }))
const resultsStyle = computed(() =>
  layout.resultsOpen
    ? { insetBlockEnd: px(GAP), insetInlineStart: px(g.value.start), insetInlineEnd: px(GAP + (pinned.value ? CARD + GAP : 0)), blockSize: px(layout.resultsHeight) }
    : { insetBlockEnd: px(GAP), insetInlineStart: px(g.value.start) },
)
const legendStyle = computed(() => ({ insetBlockEnd: px(g.value.bottom), insetInlineStart: px(g.value.start), maxInlineSize: px(Math.max(200, box.value.w - g.value.start - g.value.end)) }))
const controlsStyle = computed(() => ({ insetBlockEnd: px(g.value.bottom), insetInlineEnd: px(GAP + (pinned.value ? CARD + GAP : 0)) }))
const pinnedStyle = computed(() => ({ insetBlockStart: px(g.value.top), insetInlineEnd: px(GAP), insetBlockEnd: px(GAP), inlineSize: px(CARD) }))
const statusStyle = computed(() => ({ insetBlockStart: px(g.value.top), insetInlineStart: px(g.value.start), insetInlineEnd: px(g.value.end) }))
const toastStyle = computed(() => ({ insetBlockStart: px(g.value.top + 52), insetInlineStart: px(g.value.start), insetInlineEnd: px(g.value.end) }))

// the floating card sits beside its station (physical left/top: it follows the map, which is never mirrored)
const cardEl = ref<HTMLElement | null>(null)
const cardAt = ref<{ x: number; y: number; maxH: number } | null>(null)
/** the free map's bottom end corner holds the scale bar and the attribution (StudioMap): the floating card stays above it */
const CORNER = { w: 140, h: 64 }
function placeCard(): void {
  const id = studio.primary
  const s = id ? studio.stations.find((x) => x.station_id === id) : null
  const p = s ? studio.position(s) : null
  const scr = p ? mapRef.value?.project(p[0], p[1]) : null
  if (!scr) {
    cardAt.value = null
    return
  }
  const h = cardEl.value?.offsetHeight ?? 360
  const i = insets.value
  const minX = i.left
  const maxX = box.value.w - i.right - CARD
  // beside the station, past its wedges and the bearing handle (about 60 px at the usual zooms)
  let x = scr.x + 64
  if (x > maxX) x = scr.x - 64 - CARD
  x = Math.max(minX, Math.min(maxX, x))
  // below the status row at the top of the free map (it names what the map shows: never covered), and above the
  // scale bar when the card reaches the corner that holds it
  const cornerLeft = rtl.value ? i.left : box.value.w - i.right - CORNER.w
  const corner = x < cornerLeft + CORNER.w && x + CARD > cornerLeft ? CORNER.h : 0
  const maxH = Math.max(220, box.value.h - i.top - 48 - i.bottom - corner)
  const y = Math.max(i.top + 48, Math.min(box.value.h - i.bottom - corner - Math.min(h, maxH), scr.y - 72))
  cardAt.value = { x, y, maxH }
}
watch(() => [studio.primary, studio.selected.length, insets.value, layout.cardPinned, box.value], () => requestAnimationFrame(placeCard), { deep: true })
let cardObserver: ResizeObserver | null = null
watch(cardEl, (el) => {
  cardObserver?.disconnect()
  if (el && typeof ResizeObserver !== 'undefined') {
    cardObserver = new ResizeObserver(() => placeCard())
    cardObserver.observe(el)
  }
})
onBeforeUnmount(() => cardObserver?.disconnect())
const cardFloatStyle = computed(() =>
  cardAt.value ? { left: px(cardAt.value.x), top: px(cardAt.value.y), inlineSize: px(CARD), maxBlockSize: px(cardAt.value.maxH) } : { display: 'none' },
)
const cardPinnedNow = computed(() => layout.cardPinned)
function setPinned(v: boolean): void {
  layout.cardPinned = v
}

// ------------------------------------------------------------------ keyboard and commands
const tools: { id: MapTool; key: string; icon: Component }[] = [
  { id: 'select', key: 'V', icon: MousePointer2 },
  { id: 'add', key: 'A', icon: TowerControl },
  { id: 'move', key: 'G', icon: Move },
  { id: 'measure', key: 'M', icon: Ruler },
]
useShortcuts([
  { keys: 'v', run: () => (studio.tool = 'select') },
  { keys: 'a', run: () => (studio.tool = 'add') },
  { keys: 'g', run: () => (studio.tool = 'move') },
  { keys: 'm', run: () => (studio.tool = 'measure') },
  { keys: 'p', run: () => (studio.view3d = !studio.view3d) },
  { keys: 'f', run: fit },
  { keys: 'c', run: () => (studio.showCandidates = !studio.showCandidates) },
  { keys: 'shift+a', run: addCentre },
  { keys: 'i', run: inspectCentre },
  { keys: 'escape', run: () => ((studio.tool = 'select'), (ctx.value = null), (studio.profile = studio.profile?.point ? studio.profile : null), studio.select(null)) },
  { keys: 'delete, backspace', when: () => studio.selected.length > 0, run: () => studio.removeSelected() },
  { keys: 'ctrl+z', run: () => studio.undo() },
  { keys: 'ctrl+y, ctrl+shift+z', run: () => studio.redo() },
  { keys: 'ctrl+enter', when: () => canSimulate.value, run: simulate },
  { keys: 'ctrl+s', inInputs: true, run: () => void life.save() },
  { keys: '[', run: () => (layout.stageOpen = !layout.stageOpen) },
  { keys: ']', run: () => (studio.selected.length ? (layout.cardPinned = !layout.cardPinned) : (layout.legendOpen = !layout.legendOpen)) },
  { keys: 'b', run: () => (layout.resultsOpen = !layout.resultsOpen) },
  ...[1, 2, 3, 4, 5].map((n) => ({ keys: `digit${n}`, run: () => { const c = studio.selectedCarriers[n - 1]; if (c) studio.carrier = c.id } })),
])
provideCommands(() => [
  ...STAGES.map((id) => ({ id: `stage-${id}`, label: t('studio.stage.goTo', { stage: t(`studio.stage.${id}`) }), icon: stageIcons[id], run: () => ((layout.stage = id), (layout.stageOpen = true)) })),
  { id: 'fit', label: t('studio.tools.fit'), hint: 'F', icon: Maximize2, run: fit },
  { id: 'candidates', label: t('studio.tools.candidatesLabel'), hint: 'C', icon: CircleDot, run: () => (studio.showCandidates = !studio.showCandidates) },
  ...tools.map((tool) => ({ id: `tool-${tool.id}`, label: t(`studio.tools.${tool.id}`), hint: tool.key, icon: tool.icon, run: () => (studio.tool = tool.id) })),
  { id: 'view3d', label: t('studio.view.toggle'), hint: 'P', icon: Box, run: () => (studio.view3d = !studio.view3d) },
  { id: 'add-centre', label: t('studio.keyboard.addCentre'), hint: 'Shift+A', icon: TowerControl, run: addCentre },
  { id: 'inspect-centre', label: t('studio.keyboard.inspectCentre'), hint: 'I', icon: Crosshair, run: inspectCentre },
  { id: 'results-sheet', label: t('studio.keyboard.results'), hint: 'B', icon: BarChart3, run: () => (layout.resultsOpen = !layout.resultsOpen) },
  { id: 'save', label: t('studio.lifecycle.save'), hint: 'Ctrl+S', icon: Save, run: () => void life.save() },
  { id: 'run', label: t('studio.run.title'), hint: 'Ctrl+Enter', icon: Play, run: simulate },
  ...studio.selectedCarriers.map((c, i) => ({ id: `carrier-${c.id}`, label: `${t('studio.carrier')}: ${ghz(c.frequency_hz)} GHz`, hint: i < 5 ? String(i + 1) : undefined, icon: Crosshair, run: () => (studio.carrier = c.id) })),
])

const toolHint = computed(() => (studio.tool === 'add' || studio.tool === 'move' || studio.tool === 'measure' ? t(`studio.hint.${studio.tool}`) : null))
const attribution = computed(() => (d.variant.value.includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'))
const loadingMap = computed(() => d.buildings.isPending.value && !!d.area.value && !!d.variant.value)
// the experiment's dataset (or the area's default) has no built scene on this computer: nothing to draw
const noScene = computed(() => !!d.area.value && !hasScene(d.area.value, d.variant.value))
const noExperiment = computed(() => !studio.config && !!d.area.value && !!d.experiments.data.value && !d.areaExperiments.value.length && !studio.experimentId)
const failed = computed(() => !!studio.experimentId && d.experiment.isError.value && !studio.config)
</script>

<template>
  <div ref="root" class="studio" data-testid="studio">
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <ExperimentBar />
    </Teleport>
    <Teleport v-if="active" to="#status-slot" defer>
      <span v-if="cursor" class="studio__readout"><span>{{ t('studio.cursor') }}</span><bdi dir="ltr" class="num">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi></span>
      <span v-if="measured !== null" class="studio__readout studio__readout--strong" data-testid="measured"><Ruler :size="13" aria-hidden="true" /><bdi dir="ltr" class="num">{{ measured.toFixed(1) }} m</bdi></span>
    </Teleport>

    <!-- first in the focus order after the top bar: the workflow and the current stage's actions -->
    <header class="studio__command" :style="{ insetBlockStart: px(GAP), insetInline: px(GAP) }" data-testid="command-sheet">
      <div class="studio__row">
        <StageRail :stage="layout.stage" :states="states" :issues="issues" @stage="goStage" />
        <span class="studio__grow" />
        <ExplainedAction :reason="reasons.simulate.value">
          <template #default="{ disabled }">
            <button type="button" class="at-btn at-btn--primary studio__simulate" :disabled="disabled" :title="`${t('studio.run.button')} (Ctrl+Enter)`" data-testid="simulate" @click="simulate">
              <Play :size="15" aria-hidden="true" />{{ t('studio.run.button') }}
            </button>
          </template>
        </ExplainedAction>
      </div>
      <div class="studio__rule" aria-hidden="true" />
      <StageToolbar v-model:preview="previewOn" :stage="layout.stage" :candidates="candidateTotal" :candidate-count="candidates.length" @fit="fit" @add-centre="addCentre" />
    </header>

    <!-- the stage sheet (reading start) -->
    <div class="studio__anchor studio__stage" :style="stageStyle">
      <Sheet
        v-model:size="layout.stageWidth"
        :collapsed="!layout.stageOpen"
        :title="t(`studio.stage.${layout.stage}`)"
        :icon="stageIcons[layout.stage]"
        :meta="stageMeta"
        resize="inline-end"
        :min="sheets.stage.min"
        :max="sheets.stage.max"
        :class="{ studio__fill: layout.stageOpen }"
        testid="stage-sheet"
        @update:collapsed="(v) => (layout.stageOpen = !v)"
      >
        <StageGuide :guide="guide" :stage="layout.stage" :can-simulate="canSimulate" @go="openStage" @simulate="simulate" />
        <AreaSheet v-if="layout.stage === 'area'" />
        <StationsSheet v-else-if="layout.stage === 'stations'" />
        <CarriersSheet v-else-if="layout.stage === 'carriers'" />
        <SimulateSheet v-else-if="layout.stage === 'simulate'" />
        <RunsSheet v-else :kind="kind" @simulate="simulate" />
      </Sheet>
    </div>

    <StudioMap
      ref="mapRef"
      view-key="studio"
      :buildings="(d.buildings.data.value as never) ?? null"
      :receiver-box="d.area.value?.receiver_box ?? null"
      :clip-box="d.area.value?.clip_box ?? null"
      :fill="studio.fill"
      :category-colors="(d.presentation.data.value?.height_category_colors as Record<string, string>) ?? {}"
      :height-lut="d.presentation.data.value?.colormaps.sequential ?? []"
      :height-range="[0, 45]"
      :view3d="studio.view3d"
      :raster="mapRaster"
      :stations="markers"
      :selected-station="studio.primary"
      :selected-stations="studio.selected"
      :selected-building="studio.selectedBuilding"
      :beamwidth-deg="d.presentation.data.value?.antenna.half_power_beamwidth_deg ?? null"
      :tool="studio.tool"
      :attribution="attribution"
      :cell-outline="cell?.outline ?? null"
      :candidates="candidates"
      :handle="handle"
      :insets="insets"
      :controls="false"
      @station="(id, additive) => studio.select(id, additive ? 'toggle' : 'replace')"
      @station-moved="onMoved"
      @station-drag="(id, lon, lat) => (dragging = { id, lon, lat })"
      @add="onAdd"
      @inspect="onInspect"
      @building="onBuilding"
      @cursor="(p) => (cursor = p)"
      @measure="(m) => (measured = m)"
      @context="(lon, lat, x, y) => (ctx = { lon, lat, x, y })"
      @bearing="onBearing"
      @view="placeCard"
    />

    <StatusStack class="studio__status" :style="statusStyle" :kind="kind" :job="runningJob" :preview="showPreview ? preview : null" :tool-hint="toolHint" :live-bearing="liveBearing" :plan-counts="planCounts" />

    <!-- the selection: a card beside the station, or pinned to the end edge; a building or a grid cell -->
    <div v-if="studio.selected.length" ref="cardEl" class="studio__anchor studio__card" :style="cardPinnedNow ? pinnedStyle : cardFloatStyle">
      <BulkCard v-if="studio.selected.length > 1" :pinned="cardPinnedNow" @pin="setPinned" />
      <StationCard v-else-if="single" :key="single.station_id" :station="single" :pinned="cardPinnedNow" :color="colorOf(single.station_id)" @pin="setPinned" />
    </div>
    <div v-else-if="showBuilding" class="studio__anchor studio__card" :style="pinnedStyle">
      <BuildingCard @close="studio.selectedBuilding = null" />
    </div>
    <div v-else-if="showCell" class="studio__anchor studio__card" :style="pinnedStyle">
      <CellCard :cell="cell" :grid="grid.data.value ?? null" :source="source!" :layers="layers" :stale="stale" @close="studio.inspectAt = null" />
    </div>

    <div class="studio__anchor studio__legend" :style="legendStyle">
      <LegendCard
        v-model:open="layout.legendOpen"
        :scale="showPreview ? preview.scale.value : scale"
        :layer="showPreview ? previewLayer : layerName"
        :layers="layers"
        :no-path="noPath"
        :clamped="showPreview ? preview.clamped.value.low + preview.clamped.value.high > 0 : raster.clamped.value.low + raster.clamped.value.high > 0"
        :run-range="studio.rangeMode === 'run' && !showPreview"
        :approximate="showPreview"
        :stale="stale && !showPreview"
      />
    </div>

    <div class="studio__anchor studio__controls" :style="controlsStyle" role="group" :aria-label="t('shell.map.controls')">
      <button type="button" class="studio__ctl" :aria-label="t('map.zoomIn')" :title="t('map.zoomIn')" @click="mapRef?.map?.zoomIn()"><Plus :size="17" /></button>
      <button type="button" class="studio__ctl" :aria-label="t('map.zoomOut')" :title="t('map.zoomOut')" @click="mapRef?.map?.zoomOut()"><Minus :size="17" /></button>
      <button type="button" class="studio__ctl" :aria-label="t('map.north')" :title="t('map.north')" @click="mapRef?.map?.easeTo({ bearing: 0, pitch: studio.view3d ? 58 : 0 })"><Compass :size="17" /></button>
      <button type="button" class="studio__ctl" :aria-label="t('map.fit')" :title="`${t('map.fit')} (F)`" data-testid="map-fit" @click="fit"><Maximize2 :size="16" /></button>
      <span class="studio__ctl-sep" aria-hidden="true" />
      <button type="button" class="studio__ctl" :aria-pressed="studio.view3d" :aria-label="t('studio.view.toggle')" :title="`${studio.view3d ? t('studio.view.2d') : t('studio.view.3d')} (P)`" data-testid="map-3d" @click="studio.view3d = !studio.view3d"><Square v-if="studio.view3d" :size="16" /><Box v-else :size="16" /></button>
    </div>

    <div class="studio__anchor studio__results" :class="{ 'studio__results--open': layout.resultsOpen }" :style="resultsStyle">
      <ResultsSheet v-model:size="layout.resultsHeight" :collapsed="!layout.resultsOpen" :kind="kind" :job="job" :missing="Number(design.shownTraces.value?.missing ?? 0)" @update:collapsed="(v) => (layout.resultsOpen = !v)" @simulate="goStage('simulate')" @stage="goStage" @fix="goStage(firstIssueStage)" />
    </div>

    <div v-if="noExperiment" class="studio__center">
      <FirstRunOffer :area="d.area.value!.name" :variant="d.builtPrimary.value" />
    </div>
    <div v-else-if="failed" class="studio__center">
      <StateBlock kind="error" :title="t('studio.empty.failed')" :text="t('common.offline')" class="studio__float">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="d.experiment.refetch()">{{ t('common.retry') }}</button>
      </StateBlock>
    </div>
    <div v-else-if="d.areas.isError.value" class="studio__center">
      <StateBlock kind="error" :title="t('studio.area.failed')" :text="t('common.offline')" class="studio__float">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="d.areas.refetch()">{{ t('common.retry') }}</button>
      </StateBlock>
    </div>
    <div v-else-if="noScene" class="studio__anchor studio__loading" :style="{ insetBlockStart: px(g.top + 52), insetInlineStart: px(g.start), insetInlineEnd: px(g.end) }" data-testid="no-scene">
      <StateBlock kind="empty" :title="t('studio.map.noScene')" :text="t('studio.map.noSceneText')" compact class="studio__float">
        <RouterLink to="/study-area" class="at-btn at-btn--secondary at-btn--sm" data-testid="no-scene-open-area">{{ t('studio.area.open') }}</RouterLink>
      </StateBlock>
    </div>
    <div v-else-if="d.buildings.isError.value" class="studio__anchor studio__loading" :style="{ insetBlockStart: px(g.top + 52), insetInlineStart: px(g.start), insetInlineEnd: px(g.end) }">
      <StateBlock kind="error" :title="t('studio.map.failed')" compact class="studio__float">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="d.buildings.refetch()">{{ t('common.retry') }}</button>
      </StateBlock>
    </div>
    <div v-else-if="loadingMap" class="studio__anchor studio__loading" :style="{ insetBlockStart: px(g.top + 52), insetInlineStart: px(g.start), insetInlineEnd: px(g.end) }">
      <StateBlock kind="loading" :title="t('studio.map.loading')" compact class="studio__float" />
    </div>

    <v-menu :model-value="!!ctx" :target="ctx ? [ctx.x, ctx.y] : undefined" location="bottom start" @update:model-value="(v) => !v && (ctx = null)">
      <div class="at-pop" data-testid="context-menu">
        <p v-if="ctx" class="at-pop__head"><bdi dir="ltr" class="num">{{ ctx.lat.toFixed(5) }}°N {{ ctx.lon.toFixed(5) }}°E</bdi></p>
        <v-list density="compact" bg-color="transparent">
          <v-list-item :prepend-icon="TowerControl" :title="t('studio.context.add')" @click="ctx && onAdd(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item :prepend-icon="Crosshair" :title="t('studio.context.inspect')" @click="ctx && onInspect(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item :prepend-icon="Ruler" :title="t('studio.context.measure')" @click="ctx && ((studio.tool = 'measure'), mapRef?.measureFrom(ctx.lon, ctx.lat)); ctx = null" />
          <v-list-item :prepend-icon="Copy" :title="t('studio.context.copy')" @click="copyCoordinates" />
        </v-list>
      </div>
    </v-menu>

    <SimulateDialog v-model:open="runDialog" @started="onStarted" @failed="(m) => (toast = { text: m, error: true })" @go="(s) => ((runDialog = false), openStage(s))" />
    <ConflictDialog />
    <div v-if="toast" class="studio__anchor studio__toastrow" :style="toastStyle">
      <div class="studio__toast" :class="{ 'studio__toast--bad': toast.error }" :role="toast.error ? 'alert' : 'status'" data-testid="snack">
        <span>{{ toast.text }}</span>
        <button type="button" class="studio__toast-close" :aria-label="t('common.close')" :title="t('common.close')" @click="toast = null"><X :size="15" /></button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.studio {
  position: relative;
  block-size: 100%;
  inline-size: 100%;
  overflow: hidden;
  background: rgb(var(--v-theme-map-background));
}
.studio__command {
  position: absolute;
  z-index: 6;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.studio__row {
  display: flex;
  align-items: center;
  gap: 12px;
  block-size: 52px;
  min-inline-size: 0;
  padding-inline: 10px;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
}
.studio__row > * {
  flex-shrink: 0;
}
.studio__grow {
  flex: 1 1 0;
}
.studio__simulate {
  block-size: 36px;
  padding-inline: 16px;
}
.studio__rule {
  block-size: 1px;
  margin-inline: 12px;
  background: rgb(var(--v-theme-border));
}
.studio__anchor {
  position: absolute;
  z-index: 4;
}
.studio__stage {
  z-index: 5;
}
.studio__fill {
  block-size: 100%;
}
.studio__status {
  position: absolute;
  z-index: 3;
}
.studio__card {
  z-index: 7;
  display: flex;
  flex-direction: column;
}
.studio__legend {
  z-index: 3;
}
.studio__controls {
  display: flex;
  flex-direction: column;
  gap: 2px;
  inline-size: 44px;
  padding: 4px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.studio__ctl {
  display: grid;
  place-items: center;
  inline-size: 36px;
  block-size: 36px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.studio__ctl:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.studio__ctl[aria-pressed='true'] {
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-selected-bg));
}
.studio__ctl:focus-visible {
  outline-offset: 0;
}
.studio__ctl-sep {
  block-size: 1px;
  margin: 2px 6px;
  background: rgb(var(--v-theme-border));
}
.studio__results {
  z-index: 5;
}
/* the open results sheet fills its anchor (its height is the layout's, whatever it holds) */
.studio__results--open > :deep(.sheet) {
  block-size: 100%;
}
.studio__center {
  position: absolute;
  inset: 0;
  z-index: 8;
  display: grid;
  place-items: center;
  pointer-events: none;
}
.studio__float {
  pointer-events: auto;
  max-inline-size: 460px;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
}
.studio__loading {
  display: flex;
  justify-content: center;
  pointer-events: none;
}
.studio__toastrow {
  z-index: 9;
  display: flex;
  justify-content: center;
  pointer-events: none;
}
.studio__toast {
  display: flex;
  align-items: center;
  gap: 10px;
  max-inline-size: 560px;
  padding-block: 8px;
  padding-inline: 16px 8px;
  border-radius: 10px;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
  box-shadow: var(--bns-elev-2);
  pointer-events: auto;
}
.studio__toast--bad {
  background: rgb(var(--v-theme-error));
}
.studio__toast-close {
  display: grid;
  flex: none;
  place-items: center;
  inline-size: 26px;
  block-size: 26px;
  border-radius: 6px;
}
.studio__toast-close:hover {
  background: rgba(var(--v-theme-surface), 0.16);
}
.studio__readout {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.studio__readout--strong {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
</style>
