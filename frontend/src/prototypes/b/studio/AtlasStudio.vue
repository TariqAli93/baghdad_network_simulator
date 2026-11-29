<script setup lang="ts">
/**
 * Direction B — "Atlas": the Simulation Studio as a canvas. The map runs edge to edge; the work happens on floating
 * sheets anchored to its edges, one per stage of the workflow (Area → Stations → Carriers → Simulate → Results), the
 * results sheet at the bottom, the legend as the map's view control, a contextual card beside the selected station
 * (pinnable to the edge). Every sheet folds into a pill on the map.
 *
 * The data and the logic are the production Studio's (features/studio: store, data, design, lifecycle, actions,
 * placement; features/map; features/preview), wired here as features/studio/StudioPage.vue wires them: nothing
 * scientific is computed, nothing is mocked. Only the presentation is Atlas's.
 *
 * The address can name what to open (for the review screenshots and for links): ?experiment=<id>, ?run=<id>,
 * ?stage=<area|stations|carriers|simulate|results>, ?select=<station,…>.
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Box, Compass, Copy, Crosshair, Maximize2, Minus, Plus, Ruler, Square, TowerControl } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { onStreamEvent } from '@/api/events'
import { listRuleRoofs } from '@/api/generated/experiments/experiments'
import { getListJobsQueryKey, useListJobs } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { useShortcuts } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import type { StationMarker } from '@/features/map/StudioMap.vue'
import { PREVIEW_LAYERS, usePreview, type DragPosition, type PreviewConfig, type PreviewLayer } from '@/features/preview/preview'
import { useDesignActions } from '@/features/studio/actions'
import { cellAt, pendingRunReady, useGrid, useStudioData, type GridSource } from '@/features/studio/data'
import { ACTIVE_JOB, provideDesign } from '@/features/studio/design'
import { provideLifecycle } from '@/features/studio/lifecycle'
import { usePlacement } from '@/features/studio/placement'
import { onCarrier, useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

import StateBlock from '../ui/StateBlock.vue'
import AreaSheet from './AreaSheet.vue'
import AtlasMap, { type BearingHandle, type MapInsets } from './AtlasMap.vue'
import BulkCard from './BulkCard.vue'
import CarriersSheet from './CarriersSheet.vue'
import CellCard from './CellCard.vue'
import ConflictDialog from './ConflictDialog.vue'
import { persistAtlasLayout, STAGES, stageStates, useAtlasLayout, type StageId } from './layout'
import LegendCard from './LegendCard.vue'
import ResultsSheet from './ResultsSheet.vue'
import RunsSheet from './RunsSheet.vue'
import Sheet from './Sheet.vue'
import SimulateSheet from './SimulateSheet.vue'
import StageToolbar from './StageToolbar.vue'
import StationCard from './StationCard.vue'
import StationsSheet from './StationsSheet.vue'
import StatusStack from './StatusStack.vue'
import TopBar from './TopBar.vue'
import { stageIcons } from './icons'

const { t } = useI18n()
const ui = useUiStore()
const route = useRoute()
const router = useRouter()
const studio = useStudioStore()
const layout = useAtlasLayout()
persistAtlasLayout()

// ------------------------------------------------------------------ what the address names (before the data layer picks)
const q = (k: string) => (typeof route.query[k] === 'string' ? (route.query[k] as string) : null)
if (q('experiment') && studio.experimentId !== q('experiment')) studio.experimentId = q('experiment')
const askedStage = q('stage') as StageId | null
if (askedStage && STAGES.includes(askedStage)) {
  layout.stage = askedStage
  layout.stageOpen = true
}
const askedSelection = ref<string[] | null>(q('select')?.split(',').filter(Boolean) ?? null)

const design = provideDesign()
const life = provideLifecycle()
const d = useStudioData()
const actions = useDesignActions()
const queryClient = useQueryClient()

const pendingRun = ref<string | null>(q('run'))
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
watch(
  () => [studio.saved?.config.experiment_id, studio.stations.length] as const,
  ([loaded]) => {
    const ids = askedSelection.value
    if (!ids || !loaded || loaded !== studio.experimentId || !studio.stations.length) return
    studio.selected = ids.filter((id) => studio.stations.some((s) => s.station_id === id))
    askedSelection.value = null
  },
  { immediate: true },
)
onMounted(() => {
  if (route.query.experiment || route.query.run || route.query.stage || route.query.select) void router.replace({ query: {} })
})

// ------------------------------------------------------------------ jobs (the experiment's newest job, event-driven)
const jobs = useListJobs({ limit: 20 })
const job = computed<Job | null>(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId) ?? null)
const runningJob = computed(() => (job.value && ACTIVE_JOB.has(job.value.state) ? job.value : null))
const started = ref<string | null>(null)
const toast = ref<{ text: string; error?: boolean } | null>(null)
let toastTimer: ReturnType<typeof setTimeout> | null = null
watch(toast, (v) => {
  if (toastTimer) clearTimeout(toastTimer)
  if (v) toastTimer = setTimeout(() => (toast.value = null), 4500)
})
const stop = onStreamEvent((e) => {
  if (e.topic !== 'job' || e.type !== 'job.state') return
  const p = e.payload as { to?: string; output_run?: string | null; experiment_id?: string | null; error?: string | null }
  if (p.experiment_id !== studio.experimentId) return
  if (p.to === 'completed') {
    design.refresh()
    if (p.output_run && e.entity_id === started.value) {
      void queryClient.invalidateQueries({ queryKey: ['api', 'v1', 'runs'] })
      studio.runId = p.output_run
      studio.view = 'run'
      toast.value = { text: t('studio.run.completed', { run: p.output_run }) }
    }
  } else if (p.to === 'failed' && e.entity_id === started.value) toast.value = { text: t('studio.run.failed', { error: p.error ?? '' }), error: true }
  else if (p.to === 'cancelled' && e.entity_id === started.value) toast.value = { text: t('studio.run.cancelled') }
})
onBeforeUnmount(() => {
  stop()
  if (toastTimer) clearTimeout(toastTimer)
})
function onStarted(j: Job, known: boolean): void {
  started.value = j.job_id
  toast.value = { text: known ? t('studio.run.already') : j.state === 'queued' ? t('studio.run.queued') : t('studio.run.started') }
  void queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
}

// ------------------------------------------------------------------ the shown result (production StudioPage)
const kind = computed(() => design.kind(runningJob.value))
const source = computed<GridSource | null>(() => {
  if (studio.view === 'run') return d.runId.value ? { kind: 'run', id: d.runId.value } : null
  return design.shown.value ? { kind: 'evaluation', id: design.shown.value.evaluation_id } : null
})
const stale = computed(() => studio.view === 'design' && !!design.shown.value && !design.current.value)
const layers = computed(() => (studio.view === 'run' ? (d.runCarrier.value?.layers ?? []) : (design.shown.value?.layers ?? [])))
const layerName = computed(() => (layers.value.includes(studio.layer) ? studio.layer : null))
const grid = useGrid(source, computed(() => studio.carrier), layerName)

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

// ------------------------------------------------------------------ stations on the map (production StudioPage)
const scenarioColor = computed(() => {
  const colors = (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return colors[c?.preset ?? c?.id ?? ''] ?? '#4146c8'
})
const siteColors = computed(() => d.presentation.data.value?.site_colors ?? ['#2a6f97'])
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
    const derived = design.validation.value?.stations.find((x) => x.station_id === s.station_id)
    const core = derived?.on_carriers.find((c) => c.carrier_id === studio.carrier)?.bearings_deg ?? []
    const sectors = v && studio.showSectors ? core.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: p[0], lat: p[1], enabled: !!v, hypothetical: s.mount !== 'rooftop', sectors, color: siteColors.value[i % siteColors.value.length]! }]
  })
})
const colorOf = (id: string) => siteColors.value[Math.max(0, studio.stations.findIndex((s) => s.station_id === id)) % siteColors.value.length]!

const ruleRoofs = useQuery({
  queryKey: ['rule-roofs', computed(() => studio.config?.area), computed(() => studio.config?.variant), computed(() => studio.config?.profile), computed(() => studio.config?.rx_height_m)],
  enabled: computed(() => !!studio.config),
  staleTime: 5 * 60_000,
  retry: false,
  queryFn: ({ signal }) => listRuleRoofs({ config: studio.config as never }, signal),
})
const candidates = computed(() => (studio.showCandidates ? (ruleRoofs.data.value?.candidates ?? []).flatMap((c) => (c.lon == null || c.lat == null ? [] : [{ id: c.building_id, lon: c.lon, lat: c.lat }])) : []))

// ------------------------------------------------------------------ the bearing handle (direct manipulation)
const liveBearing = ref<{ id: string; deg: number } | null>(null)
const handle = computed<BearingHandle | null>(() => {
  if (studio.view !== 'design' || studio.selected.length !== 1 || !studio.carrier) return null
  const s = studio.selection[0]
  const p = s ? studio.position(s) : null
  const v = s ? onCarrier(s, studio.carrier) : null
  if (!s || !p || !v || v.pattern === 'iso' || !studio.showSectors) return null
  return { stationId: s.station_id, lon: p[0], lat: p[1], bearingDeg: v.azimuth_deg }
})
function onBearing(id: string, deg: number, final: boolean): void {
  if (!final) {
    liveBearing.value = { id, deg }
    return
  }
  liveBearing.value = null
  const s = studio.stations.find((x) => x.station_id === id)
  if (!s || !studio.carrier) return
  if (s.carriers == null) studio.edit((x) => {
    const y = x.stations.find((z) => z.station_id === id)
    if (y) y.azimuth_deg = deg
  })
  else void actions.stationCarrier(id, 'set', studio.carrier, 'azimuth_deg', deg)
}

// ------------------------------------------------------------------ inspection, placement, context menu
const mapRef = ref<InstanceType<typeof AtlasMap> | null>(null)
const cursor = ref<{ lon: number; lat: number } | null>(null)
const measured = ref<number | null>(null)
const ctx = ref<{ lon: number; lat: number; x: number; y: number } | null>(null)
const cell = computed(() => (grid.data.value && studio.inspectAt ? cellAt(grid.data.value.meta, studio.inspectAt.lon, studio.inspectAt.lat) : null))
function onInspect(lon: number, lat: number): void {
  studio.select(null)
  studio.inspectAt = { lon, lat }
}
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
function centre(): { lon: number; lat: number } | null {
  const c = mapRef.value?.map?.getCenter()
  return c ? { lon: c.lng, lat: c.lat } : null
}
function copyCoordinates(): void {
  if (ctx.value) void navigator.clipboard?.writeText(`${ctx.value.lat.toFixed(6)}, ${ctx.value.lon.toFixed(6)}`)
  ctx.value = null
}

const canSimulate = computed(() => !!studio.config && studio.selectedCarriers.length > 0 && studio.stations.some((s) => s.enabled) && !design.errors.value.length)
const asking = ref(false)
function simulate(): void {
  layout.stage = 'simulate'
  layout.stageOpen = true
  if (canSimulate.value) asking.value = true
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
    transmittingCarriers: (design.validation.value?.carriers ?? []).filter((c) => c.transmitting_stations.length).length,
    carrierErrors: design.errors.value.filter((e) => !!e.carrier && !e.station).length,
    kind: kind.value,
    missing: design.traces.value?.all?.missing ?? null,
    jobs: design.traces.value?.all?.jobs ?? null,
    viewingRun: studio.view === 'run' && !!d.runId.value,
  }),
)
const issues = computed(() => ({
  stations: design.errors.value.filter((e) => !!e.station).length,
  carriers: design.errors.value.filter((e) => !!e.carrier && !e.station).length,
  simulate: design.errors.value.filter((e) => !e.station && !e.carrier).length,
}))
function goStage(id: StageId): void {
  if (layout.stage === id) layout.stageOpen = !layout.stageOpen
  else {
    layout.stage = id
    layout.stageOpen = true
  }
  if (id === 'results') layout.resultsOpen = true
}
const stageMeta = computed(() => {
  switch (layout.stage) {
    case 'stations':
      return t('protoB.stage.meta.stations', { on: studio.stations.filter((s) => s.enabled).length, n: studio.stations.length })
    case 'carriers':
      return t('protoB.stage.meta.carriers', { on: studio.selectedCarriers.length, n: d.carriers.value.length })
    case 'simulate':
      return design.traces.value?.all ? (design.traces.value.all.missing ? t('protoB.toolbar.toTrace', { n: design.traces.value.all.missing }) : t('protoB.toolbar.allCached')) : ''
    case 'results':
      return t('protoB.stage.meta.results', { n: d.viewedRuns.value.length })
    default:
      return d.area.value?.name ?? ''
  }
})

// ------------------------------------------------------------------ geometry: sheets on the map, the free map between them
const G = 12
const COMMAND = 96
const CONTROLS = 44
const top = G + COMMAND + G
const rtl = computed(() => ui.lang === 'ar')
const vw = ref(typeof window !== 'undefined' ? window.innerWidth : 1920)
const vh = ref(typeof window !== 'undefined' ? window.innerHeight : 1080)
function onResize(): void {
  vw.value = window.innerWidth
  vh.value = window.innerHeight
}
onMounted(() => window.addEventListener('resize', onResize))
onBeforeUnmount(() => window.removeEventListener('resize', onResize))
const start = computed(() => (layout.stageOpen ? G + layout.stageWidth + G : G))
const bottom = computed(() => (layout.resultsOpen ? G + layout.resultsHeight + G : G + 40 + G))
const end = computed(() => G + (pinned.value ? 340 + G : 0) + CONTROLS + G)
const insets = computed<MapInsets>(() => ({ top, bottom: bottom.value, left: rtl.value ? end.value : start.value, right: rtl.value ? start.value : end.value }))
const sheetStyle = computed(() => ({ insetBlockStart: `${top}px`, insetInlineStart: `${G}px`, insetBlockEnd: `${G}px`, inlineSize: `${layout.stageWidth}px` }))
const showCell = computed(() => !studio.selected.length && !!studio.inspectAt && !!source.value && !!studio.carrier)
/** a pinned card is a full-height sheet at the end edge (the stage sheet's mirror); the results sheet runs between them */
const pinned = computed(() => (layout.cardPinned && studio.selected.length > 0) || showCell.value)
const resultsStyle = computed(() => ({ insetBlockEnd: `${G}px`, insetInlineStart: `${start.value}px`, insetInlineEnd: `${pinned.value ? G + 340 + G : G}px`, blockSize: layout.resultsOpen ? `${layout.resultsHeight}px` : undefined }))
const legendStyle = computed(() => ({ insetBlockEnd: `${bottom.value}px`, insetInlineStart: `${start.value}px` }))
const controlsStyle = computed(() => ({ insetBlockEnd: `${bottom.value + 36}px`, insetInlineEnd: `${G + (pinned.value ? 340 + G : 0)}px` }))
const pinnedStyle = computed(() => ({ insetBlockStart: `${top}px`, insetInlineEnd: `${G}px`, insetBlockEnd: `${G}px`, inlineSize: '340px' }))
const statusStyle = computed(() => ({ insetBlockStart: `${top}px`, insetInlineStart: `${layout.stageOpen ? start.value : G + 230}px`, insetInlineEnd: `${end.value}px` }))

// the floating card sits beside its station (physical left/top: it follows the map, which is never mirrored)
const cardEl = ref<HTMLElement | null>(null)
const cardAt = ref<{ x: number; y: number } | null>(null)
function placeCard(): void {
  const id = studio.primary
  const s = id ? studio.stations.find((x) => x.station_id === id) : null
  const p = s ? studio.position(s) : null
  const scr = p ? mapRef.value?.project(p[0], p[1]) : null
  if (!scr) {
    cardAt.value = null
    return
  }
  const w = 340
  const h = cardEl.value?.offsetHeight ?? 360
  const i = insets.value
  const minX = i.left
  const maxX = vw.value - i.right - w
  // beside the station, past its wedges and the bearing handle (about 60 px at the usual zooms)
  let x = scr.x + 64
  if (x > maxX) x = scr.x - 64 - w
  x = Math.max(minX, Math.min(maxX, x))
  // below the status row at the top of the free map (it names what the map shows: never covered)
  const y = Math.max(i.top + 48, Math.min(vh.value - i.bottom - h, scr.y - 72))
  cardAt.value = { x, y }
}
watch(() => [studio.primary, studio.selected.length, insets.value, layout.cardPinned, vw.value, vh.value], () => requestAnimationFrame(placeCard), { deep: true })
// the card grows ("More", a carrier switched on): it is placed again so it stays inside the free map
let cardObserver: ResizeObserver | null = null
watch(cardEl, (el) => {
  cardObserver?.disconnect()
  if (el && typeof ResizeObserver !== 'undefined') {
    cardObserver = new ResizeObserver(() => placeCard())
    cardObserver.observe(el)
  }
})
onBeforeUnmount(() => cardObserver?.disconnect())
const cardFloatStyle = computed(() => (cardAt.value ? { left: `${cardAt.value.x}px`, top: `${cardAt.value.y}px`, inlineSize: '340px', maxBlockSize: `${vh.value - insets.value.top - 48 - insets.value.bottom}px` } : { display: 'none' }))
const single = computed(() => (studio.selection.length === 1 ? studio.selection[0]! : null))

// ------------------------------------------------------------------ keyboard
useShortcuts([
  { keys: 'v', run: () => (studio.tool = 'select') },
  { keys: 'a', run: () => (studio.tool = 'add') },
  { keys: 'g', run: () => (studio.tool = 'move') },
  { keys: 'm', run: () => (studio.tool = 'measure') },
  { keys: 'p', run: () => (studio.view3d = !studio.view3d) },
  { keys: 'f', run: () => mapRef.value?.fitArea() },
  { keys: 'c', run: () => (studio.showCandidates = !studio.showCandidates) },
  { keys: 'shift+a', run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { keys: 'i', run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { keys: 'escape', run: () => ((studio.tool = 'select'), (studio.inspectAt = null), studio.select(null)) },
  { keys: 'delete, backspace', when: () => studio.selected.length > 0, run: () => studio.removeSelected() },
  { keys: 'ctrl+z', run: () => studio.undo() },
  { keys: 'ctrl+y, ctrl+shift+z', run: () => studio.redo() },
  { keys: 'ctrl+enter', when: () => canSimulate.value, run: simulate },
  { keys: 'ctrl+s', inInputs: true, run: () => void life.save() },
  { keys: '[', run: () => (layout.stageOpen = !layout.stageOpen) },
  { keys: 'b', run: () => (layout.resultsOpen = !layout.resultsOpen) },
  { keys: 'l', run: () => (layout.legendOpen = !layout.legendOpen) },
  ...STAGES.map((id, i) => ({ keys: `alt+digit${i + 1}`, run: () => goStage(id) })),
  ...[1, 2, 3, 4, 5, 6].map((n) => ({ keys: `digit${n}`, run: () => { const c = studio.selectedCarriers[n - 1]; if (c) studio.carrier = c.id } })),
])

const attribution = computed(() => (d.variant.value.includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'))
const loadingMap = computed(() => d.buildings.isPending.value && !!d.area.value)
</script>

<template>
  <div class="atlas" :class="{ 'atlas--rtl': rtl }" data-testid="b-studio">
    <!-- first in the focus order (the map and its marks follow), drawn above the map. The command sheet: experiment, stage rail, job status (row 1); the current stage's actions (row 2) -->
    <header class="atlas__command" :style="{ insetBlockStart: `${G}px`, insetInline: `${G}px` }">
      <TopBar :stage="layout.stage" :states="states" :issues="issues" @stage="goStage" />
      <div class="atlas__rule" />
      <StageToolbar
        v-model:preview="previewOn"
        :stage="layout.stage"
        :candidates="ruleRoofs.data.value?.candidates.length ?? null"
        :can-simulate="canSimulate"
        :running="!!runningJob"
        @fit="mapRef?.fitArea()"
        @add-centre="() => { const c = centre(); if (c) void onAdd(c.lon, c.lat) }"
        @simulate="simulate"
      />
    </header>

    <AtlasMap
      ref="mapRef"
      view-key="proto-b"
      :buildings="(d.buildings.data.value as never) ?? null"
      :receiver-box="d.area.value?.receiver_box ?? null"
      :clip-box="d.area.value?.clip_box ?? null"
      :fill="studio.fill"
      :category-colors="(d.presentation.data.value?.height_category_colors as Record<string, string>) ?? {}"
      :height-lut="d.presentation.data.value?.colormaps.sequential ?? []"
      :height-range="[0, 45]"
      :view3d="studio.view3d"
      :raster="mapRaster"
      :plate="!!mapRaster"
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
      :ctl-offset="{ left: rtl && pinned ? 340 + G : 0, right: !rtl && pinned ? 340 + G : 0 }"
      @station="(id, additive) => studio.select(id, additive ? 'toggle' : 'replace')"
      @station-moved="onMoved"
      @station-drag="(id, lon, lat) => (dragging = { id, lon, lat })"
      @add="onAdd"
      @inspect="onInspect"
      @building="(id) => (studio.selectedBuilding = id)"
      @cursor="(p) => (cursor = p)"
      @measure="(m) => (measured = m)"
      @context="(lon, lat, x, y) => (ctx = { lon, lat, x, y })"
      @bearing="onBearing"
      @view="placeCard"
    />


    <!-- the stage sheet (start edge) -->
    <div class="atlas__anchor" :style="layout.stageOpen ? sheetStyle : { insetBlockStart: `${top}px`, insetInlineStart: `${G}px` }">
      <Sheet
        v-model:size="layout.stageWidth"
        :collapsed="!layout.stageOpen"
        :title="t(`protoB.stage.${layout.stage}`)"
        :icon="stageIcons[layout.stage]"
        :meta="stageMeta"
        resize="inline-end"
        :min="320"
        :max="520"
        :class="{ atlas__fill: layout.stageOpen }"
        testid="b-stage-sheet"
        @update:collapsed="(v) => (layout.stageOpen = !v)"
      >
        <template #meta><span class="atlas__meta">{{ stageMeta }}</span></template>
        <AreaSheet v-if="layout.stage === 'area'" />
        <StationsSheet v-else-if="layout.stage === 'stations'" />
        <CarriersSheet v-else-if="layout.stage === 'carriers'" />
        <SimulateSheet v-else-if="layout.stage === 'simulate'" v-model:asking="asking" :job="runningJob" @started="onStarted" @failed="(m) => (toast = { text: m, error: true })" />
        <RunsSheet v-else :kind="kind" />
      </Sheet>
    </div>

    <StatusStack class="atlas__status" :style="statusStyle" :kind="kind" :job="runningJob" :preview="showPreview ? preview : null" :tool-hint="studio.tool !== 'select' ? t(`studio.hint.${studio.tool}`) : null" :live-bearing="liveBearing" />

    <div class="atlas__anchor atlas__legend" :style="legendStyle">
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

    <div class="atlas__anchor atlas__controls" :style="controlsStyle" role="group" :aria-label="t('protoB.map.controls')">
      <button type="button" class="atlas__ctl" :aria-label="t('map.zoomIn')" :title="t('map.zoomIn')" @click="mapRef?.map?.zoomIn()"><Plus :size="17" /></button>
      <button type="button" class="atlas__ctl" :aria-label="t('map.zoomOut')" :title="t('map.zoomOut')" @click="mapRef?.map?.zoomOut()"><Minus :size="17" /></button>
      <button type="button" class="atlas__ctl" :aria-label="t('map.north')" :title="t('map.north')" @click="mapRef?.map?.easeTo({ bearing: 0, pitch: studio.view3d ? 58 : 0 })"><Compass :size="17" /></button>
      <button type="button" class="atlas__ctl" :aria-label="t('map.fit')" :title="`${t('map.fit')} (F)`" @click="mapRef?.fitArea()"><Maximize2 :size="16" /></button>
      <span class="atlas__ctl-sep" />
      <button type="button" class="atlas__ctl" :aria-pressed="studio.view3d" :aria-label="t('studio.view.toggle')" :title="`${studio.view3d ? t('studio.view.2d') : t('studio.view.3d')} (P)`" @click="studio.view3d = !studio.view3d"><Square v-if="studio.view3d" :size="16" /><Box v-else :size="16" /></button>
    </div>

    <div v-if="cursor || measured !== null" class="atlas__anchor atlas__readout" :style="{ insetBlockEnd: `${bottom + 4}px`, insetInlineEnd: `${end}px` }" aria-live="off">
      <span v-if="measured !== null" class="atlas__measure"><Ruler :size="14" /><bdi dir="ltr">{{ measured.toFixed(1) }} m</bdi></span>
      <bdi v-if="cursor" dir="ltr">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
    </div>

    <div class="atlas__anchor atlas__results" :style="resultsStyle">
      <ResultsSheet v-model:size="layout.resultsHeight" :collapsed="!layout.resultsOpen" :kind="kind" :job="job" :missing="Number(design.shownTraces.value?.missing ?? 0)" @update:collapsed="(v) => (layout.resultsOpen = !v)" @simulate="goStage('simulate')" />
    </div>

    <!-- the selection: a card beside the station, or pinned to the end edge -->
    <div v-if="studio.selected.length" ref="cardEl" class="atlas__anchor atlas__card" :class="{ 'atlas__card--pinned': layout.cardPinned }" :style="layout.cardPinned ? pinnedStyle : cardFloatStyle">
      <BulkCard v-if="studio.selected.length > 1" :pinned="layout.cardPinned" @pin="(v) => (layout.cardPinned = v)" />
      <StationCard v-else-if="single" :key="single.station_id" :station="single" :pinned="layout.cardPinned" :color="colorOf(single.station_id)" @pin="(v) => (layout.cardPinned = v)" />
    </div>
    <div v-else-if="showCell" class="atlas__anchor atlas__card atlas__card--pinned" :style="pinnedStyle">
      <CellCard :cell="cell" :grid="grid.data.value ?? null" :source="source!" :layers="layers" :stale="stale" @close="studio.inspectAt = null" />
    </div>

    <div v-if="!d.experiments.isPending.value && !studio.config && !d.experiment.isPending.value" class="atlas__empty">
      <StateBlock kind="empty" :title="t('protoB.empty.title')" :text="t('protoB.empty.text')" />
    </div>
    <div v-else-if="loadingMap" class="atlas__anchor atlas__loading" :style="{ insetBlockStart: `${top + 56}px`, insetInlineStart: `${start}px`, insetInlineEnd: `${end}px` }">
      <StateBlock kind="loading" :title="t('protoB.map.loading')" compact />
    </div>
    <div v-if="d.experiment.isError.value && studio.experimentId" class="atlas__empty">
      <StateBlock kind="error" :title="t('protoB.empty.failed')" :text="t('common.offline')"><button type="button" class="b-btn b-btn--secondary" @click="d.experiment.refetch()">{{ t('common.retry') }}</button></StateBlock>
    </div>

    <v-menu :model-value="!!ctx" :target="ctx ? [ctx.x, ctx.y] : undefined" location="bottom start" @update:model-value="(v) => !v && (ctx = null)">
      <div class="b-pop" data-testid="b-context-menu">
        <p v-if="ctx" class="b-pop__head"><bdi dir="ltr">{{ ctx.lat.toFixed(5) }}°N {{ ctx.lon.toFixed(5) }}°E</bdi></p>
        <v-list density="compact" bg-color="transparent">
          <v-list-item :prepend-icon="TowerControl" :title="t('studio.context.add')" @click="ctx && onAdd(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item :prepend-icon="Crosshair" :title="t('studio.context.inspect')" @click="ctx && onInspect(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item :prepend-icon="Ruler" :title="t('studio.context.measure')" @click="ctx && ((studio.tool = 'measure'), mapRef?.measureFrom(ctx.lon, ctx.lat)); ctx = null" />
          <v-list-item :prepend-icon="Copy" :title="t('studio.context.copy')" @click="copyCoordinates" />
        </v-list>
      </div>
    </v-menu>

    <ConflictDialog />
    <div v-if="toast" class="atlas__toast" :class="{ 'atlas__toast--bad': toast.error }" role="status" data-testid="b-toast">{{ toast.text }}</div>
  </div>
</template>

<style scoped>
.atlas {
  position: relative;
  block-size: 100dvh;
  inline-size: 100%;
  overflow: hidden;
  background: rgb(var(--v-theme-map-background));
}
.atlas__command {
  position: absolute;
  z-index: 6;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
}
.atlas__rule {
  block-size: 1px;
  margin-inline: 12px;
  background: rgb(var(--v-theme-border));
}
.atlas__anchor {
  position: absolute;
  z-index: 4;
}
.atlas__fill {
  block-size: 100%;
}
.atlas__meta {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.atlas__status {
  position: absolute;
  z-index: 3;
}
.atlas__legend {
  z-index: 3;
  margin-block-end: 0;
}
.atlas__controls {
  display: flex;
  flex-direction: column;
  inline-size: 44px;
  padding: 4px;
  gap: 2px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
}
.atlas__ctl {
  display: grid;
  place-items: center;
  inline-size: 36px;
  block-size: 36px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.atlas__ctl:hover {
  background: rgba(var(--v-theme-ink), 0.06);
  color: rgb(var(--v-theme-ink));
}
.atlas__ctl[aria-pressed='true'] {
  background: rgb(var(--v-theme-selected-bg));
  color: rgb(var(--v-theme-ink));
}
.atlas__ctl:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 1px;
}
.atlas__ctl-sep {
  block-size: 1px;
  margin: 2px 6px;
  background: rgb(var(--v-theme-border));
}
.atlas__readout {
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
  background: rgba(var(--v-theme-surface), 0.92);
  box-shadow: 0 0 0 1px rgb(var(--v-theme-border));
  pointer-events: none;
}
.atlas__measure {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
}
.atlas__results {
  z-index: 5;
}
/* the open results sheet fills its anchor (its height is the layout's, whatever it holds) */
.atlas__results > :deep(.sheet) {
  block-size: 100%;
}
.atlas__card {
  z-index: 7;
  display: flex;
  flex-direction: column;
}
.atlas__empty {
  position: absolute;
  inset: 0;
  z-index: 8;
  display: grid;
  place-items: center;
  pointer-events: none;
}
.atlas__empty > * {
  pointer-events: auto;
  max-inline-size: 440px;
  box-shadow: var(--b-elev-2);
  background: rgb(var(--v-theme-surface));
}
.atlas__loading {
  display: flex;
  justify-content: center;
  pointer-events: none;
}
.atlas__loading > * {
  box-shadow: var(--b-elev-1);
  background: rgb(var(--v-theme-surface));
}
.atlas__toast {
  position: absolute;
  z-index: 9;
  inset-block-start: 128px;
  inset-inline-start: 50%;
  translate: -50% 0;
  max-inline-size: 560px;
  padding: 10px 16px;
  border-radius: 10px;
  font-size: 14px;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
  box-shadow: var(--b-elev-2);
}
.atlas--rtl .atlas__toast {
  translate: 50% 0;
}
.atlas__toast--bad {
  background: rgb(var(--v-theme-error));
}
</style>
