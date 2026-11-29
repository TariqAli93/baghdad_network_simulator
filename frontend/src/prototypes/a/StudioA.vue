<script setup lang="ts">
/**
 * Direction A — "Instrument": the Simulation Studio as a docked, tool-centric workspace. The logic is the production
 * Studio's (features/studio/StudioPage.vue: the same stores, composables, API calls and keyboard), laid out as one
 * command strip, the map in the centre, the network (start), the inspector (end) and the results bay (below the map)
 * docked around it, and a status line. Nothing scientific is computed here.
 *
 * Review deep links (query, applied once the experiment has loaded): ?experiment=<id> &run=<id> &select=<id,id>
 * &carrier=<id> &inspect=<carrier id> &layer=<layer> &tab=<results tab>.
 */
import { Box, CircleDot, Command as CommandIcon, Compass, Copy, Crosshair, Maximize2, Minus, Plus, MousePointer2, Move, PanelBottom, PanelLeft, PanelRight, Play, Ruler, Save, Spline, Power, Layers, TowerControl, Trash2, Undo2 } from '@lucide/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useTheme } from 'vuetify'

import { onStreamEvent } from '@/api/events'
import { listRuleRoofs } from '@/api/generated/experiments/experiments'
import { getListJobsQueryKey, useListJobs } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { provideCommands } from '@/composables/commands'
import { useShortcuts } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import type { MapTool, StationMarker } from '@/features/map/StudioMap.vue'
import { PREVIEW_LAYERS, usePreview, type DragPosition, type PreviewConfig, type PreviewLayer } from '@/features/preview/preview'
import { useDesignActions } from '@/features/studio/actions'
import ConflictDialog from '@/features/studio/ConflictDialog.vue'
import { cellAt, pendingRunReady, useGrid, useStudioData, type GridSource } from '@/features/studio/data'
import { ACTIVE_JOB, provideDesign } from '@/features/studio/design'
import FirstRunOffer from '@/features/studio/FirstRunOffer.vue'
import { provideLifecycle } from '@/features/studio/lifecycle'
import { usePointOverlay, type OverlayPoint } from '@/features/studio/overlay'
import { usePlacement } from '@/features/studio/placement'
import SimulateDialog from '@/features/studio/SimulateDialog.vue'
import { onCarrier, useStudioStore } from '@/features/studio/store'
import { db, ghz, mbps, pct, stamp } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import { provideInstrument, type ResultsTab } from './context'
import InspectorPane from './inspector/InspectorPane.vue'
import InstrumentMap from './map/InstrumentMap.vue'
import Legend from './map/Legend.vue'
import MapCaption from './map/MapCaption.vue'
import NetworkPane from './network/NetworkPane.vue'
import ResultsPane from './results/ResultsPane.vue'
import { useResultRows } from './results/rows'
import CommandStrip from './shell/CommandStrip.vue'
import DockFrame from './shell/DockFrame.vue'
import Palette from './shell/Palette.vue'
import StatusLine from './shell/StatusLine.vue'
import ClassBadge from './ui/ClassBadge.vue'
import Val from './ui/Val.vue'

const SCREEN = 'proto-a'
/** first-strong isolate: a Latin run inside an Arabic command label keeps its own order */
const ISO = String.fromCharCode(0x2068)
const PDI = String.fromCharCode(0x2069)
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const design = provideDesign()
const life = provideLifecycle()
const ia = provideInstrument()
const d = useStudioData()
const actions = useDesignActions()
const results = useResultRows(design)
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const theme = useTheme()

// ------------------------------------------------------------------ review deep links (applied once, after the experiment loads)
const q = (k: string) => (typeof route.query[k] === 'string' && route.query[k] ? (route.query[k] as string) : null)
const pending = ref({ experiment: q('experiment'), run: q('run'), select: q('select'), carrier: q('carrier'), inspect: q('inspect'), layer: q('layer'), tab: q('tab') })
if (pending.value.experiment) studio.experimentId = pending.value.experiment
if (Object.values(pending.value).some(Boolean)) void router.replace({ query: {} })
watch(
  [() => studio.saved?.config.experiment_id ?? null, () => d.experiments.data.value, () => (studio.experimentId ? d.experiment.isError.value : d.experiments.isError.value)] as const,
  ([loaded, list, failed]) => {
    const p = pending.value
    if (!Object.values(p).some(Boolean)) return
    if (!pendingRunReady({ experimentId: studio.experimentId, loaded, listed: list?.length, failed })) return
    if (p.select) studio.select(null)
    for (const id of (p.select ?? '').split(',').filter(Boolean)) studio.select(id, 'toggle')
    if (p.carrier) studio.carrier = p.carrier
    if (p.layer) studio.layer = p.layer
    if (p.inspect) ia.inspect(p.inspect)
    if (p.tab) ia.resultsTab.value = p.tab as ResultsTab
    if (p.run) {
      studio.runId = p.run
      studio.view = 'run'
    }
    pending.value = { experiment: null, run: null, select: null, carrier: null, inspect: null, layer: null, tab: null }
  },
  { immediate: true },
)

const cursor = ref<{ lon: number; lat: number } | null>(null)
const mapRef = ref<InstanceType<typeof InstrumentMap> | null>(null)
const dock = ref<InstanceType<typeof DockFrame> | null>(null)
const measured = ref<number | null>(null)
const zoom = ref<number | null>(null)
const runDialog = ref(false)

// ------------------------------------------------------------------ the experiment's newest job (event-driven list), as in production
const jobs = useListJobs({ limit: 20 })
const job = computed<Job | null>(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId) ?? null)
const runningJob = computed(() => (job.value && ACTIVE_JOB.has(job.value.state) ? job.value : null))
const started = ref<string | null>(null)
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
      ia.say(t('studio.run.completed', { run: p.output_run }))
    }
  } else if (p.to === 'failed' && e.entity_id === started.value) ia.say(t('studio.run.failed', { error: p.error ?? '' }), true)
  else if (p.to === 'cancelled' && e.entity_id === started.value) ia.say(t('studio.run.cancelled'))
})
onBeforeUnmount(stop)
function onStarted(j: Job, known: boolean): void {
  started.value = j.job_id
  ia.say(known ? t('studio.run.already') : j.state === 'queued' ? t('studio.run.queued') : t('studio.run.started'))
  void queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
}

// ------------------------------------------------------------------ the shown carrier's result (production rules)
const kind = computed(() => design.kind(runningJob.value))
const source = computed<GridSource | null>(() => {
  if (studio.view === 'run') return d.runId.value ? { kind: 'run', id: d.runId.value } : null
  return design.shown.value ? { kind: 'evaluation', id: design.shown.value.evaluation_id } : null
})
const stale = computed(() => studio.view === 'design' && !!design.shown.value && !design.current.value)
const layers = computed(() => (studio.view === 'run' ? (d.runCarrier.value?.layers ?? []) : (design.shown.value?.layers ?? [])))
const layerName = computed(() => (layers.value.includes(studio.layer) ? studio.layer : null))
const grid = useGrid(source, computed(() => studio.carrier), layerName)

// approximate preview (never a result): on the map with its label only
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
const gridLoading = computed(() => grid.isFetching.value && !grid.data.value)
const gridFailed = computed(() => grid.isError.value)

// ------------------------------------------------------------------ stations on the map (production rules)
const scenarioColor = computed(() => {
  const colors = (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return colors[c?.preset ?? c?.id ?? ''] ?? '#4146c8'
})
const runMarkers = computed<StationMarker[] | null>(() => {
  const r = d.run.data.value
  if (studio.view !== 'run' || !r || r.run_id !== d.runId.value) return null
  const siteColors = d.presentation.data.value?.site_colors ?? ['#2a6f97']
  return r.stations.flatMap((s, i) => {
    if (s.lon == null || s.lat == null) return []
    const per = (s.carrier_antennas as Record<string, { sector_bearings_deg?: number[] | null }> | null)?.[studio.carrier ?? '']
    const recorded = s.carrier_antennas ? (per?.sector_bearings_deg ?? []) : (s.sector_bearings_deg ?? [])
    const sectors = studio.showSectors && s.in_run ? recorded.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: s.lon, lat: s.lat, enabled: s.in_run, hypothetical: s.mount === 'hypothetical', sectors, color: siteColors[i % siteColors.length]! }]
  })
})
const markers = computed<StationMarker[]>(() => {
  if (runMarkers.value) return runMarkers.value
  const siteColors = d.presentation.data.value?.site_colors ?? ['#2a6f97']
  return studio.stations.flatMap((s, i) => {
    const p = studio.position(s)
    if (!p) return []
    const v = studio.carrier ? onCarrier(s, studio.carrier) : null
    const derived = design.validation.value?.stations.find((x) => x.station_id === s.station_id)
    const core = derived?.on_carriers.find((c) => c.carrier_id === studio.carrier)?.bearings_deg ?? []
    const sectors = v && studio.showSectors ? core.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: p[0], lat: p[1], enabled: !!v, hypothetical: s.mount !== 'rooftop', sectors, color: siteColors[i % siteColors.length]! }]
  })
})

const ruleRoofs = useQuery({
  queryKey: ['rule-roofs', computed(() => studio.config?.area), computed(() => studio.config?.variant), computed(() => studio.config?.profile), computed(() => studio.config?.rx_height_m)],
  enabled: computed(() => studio.showCandidates && !!studio.config),
  staleTime: 5 * 60_000,
  retry: false,
  queryFn: ({ signal }) => listRuleRoofs({ config: studio.config as never }, signal),
})
const candidates = computed(() => (studio.showCandidates ? (ruleRoofs.data.value?.candidates ?? []).flatMap((c) => (c.lon == null || c.lat == null ? [] : [{ id: c.building_id, lon: c.lon, lat: c.lat }])) : []))
const candidateCount = computed(() => ruleRoofs.data.value?.candidates.length ?? design.validation.value?.dataset?.rule_roofs ?? null)
const fit = () => mapRef.value?.fitArea()

// ------------------------------------------------------------------ inspection, placement
const cell = computed(() => (grid.data.value && studio.inspectAt ? cellAt(grid.data.value.meta, studio.inspectAt.lon, studio.inspectAt.lat) : null))
function onInspect(lon: number, lat: number): void {
  if (studio.profile && !studio.profile.point) {
    studio.profile = { ...studio.profile, point: { lon, lat } }
    return
  }
  ia.inspect(null)
  studio.select(null)
  studio.inspectAt = { lon, lat }
}
const overlayPoints = computed<OverlayPoint[]>(() => [...studio.planPreview, ...(studio.profile?.point ? [{ ...studio.profile.point, kind: 'profile' as const, id: studio.profile.stationId }] : [])])
const previewCounts = computed(() => ({
  station: studio.planPreview.filter((p) => p.kind === 'station').length,
  unplaced: studio.planPreview.filter((p) => p.kind === 'unplaced').length,
  candidate: studio.planPreview.filter((p) => p.kind === 'candidate').length,
}))
usePointOverlay(
  () => mapRef.value?.map ?? null,
  overlayPoints,
  () => {
    const c = (theme.current.value.colors ?? {}) as Record<string, string>
    return { accent: c.primary ?? '#55c4e4', muted: c['ink-3'] ?? '#888', ink: c.ink ?? '#222' }
  },
)
const placement = usePlacement()
watch(raster.error, (e) => e && ia.say(`${t('studio.results.rasterFailed')} (${e})`, true))
watch(placement.message, (m) => {
  if (m) ia.say(m, true)
  placement.message.value = null
})
watch(life.message, (m) => {
  if (m) ia.say(t(m.text, m.params ?? {}), m.error)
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
function onStation(id: string, additive: boolean): void {
  ia.inspect(null)
  studio.select(id, additive ? 'toggle' : 'replace')
}

const canSimulate = computed(() => !!studio.config && studio.selectedCarriers.length > 0 && studio.stations.some((s) => s.enabled) && !design.errors.value.length)

// ------------------------------------------------------------------ context menu (stations and the map)
const menuStation = computed(() => (ia.menu.value?.kind === 'station' ? (studio.stations.find((s) => s.station_id === ia.menu.value?.id) ?? null) : null))
const menuPos = computed(() => (menuStation.value ? studio.position(menuStation.value) : null))
function closeMenu(): void {
  ia.menu.value = null
}
function act(fn: () => void): void {
  fn()
  closeMenu()
}
function copyCoordinates(lat: number, lon: number): void {
  void navigator.clipboard?.writeText(`${lat.toFixed(6)}, ${lon.toFixed(6)}`)
}
function toggleStation(id: string): void {
  studio.edit((draft) => {
    const s = draft.stations.find((x) => x.station_id === id)
    if (s) s.enabled = !s.enabled
  })
}

// ------------------------------------------------------------------ keyboard and commands
const tools: { id: MapTool; key: string; icon: typeof MousePointer2 }[] = [
  { id: 'select', key: 'V', icon: MousePointer2 },
  { id: 'add', key: 'A', icon: TowerControl },
  { id: 'move', key: 'G', icon: Move },
  { id: 'measure', key: 'M', icon: Ruler },
]
useShortcuts([
  { keys: 'ctrl+k', inInputs: true, run: () => (ia.paletteOpen.value = !ia.paletteOpen.value) },
  { keys: 'v', run: () => (studio.tool = 'select') },
  { keys: 'a', run: () => (studio.tool = 'add') },
  { keys: 'g', run: () => (studio.tool = 'move') },
  { keys: 'm', run: () => (studio.tool = 'measure') },
  { keys: 'p', run: () => (studio.view3d = !studio.view3d) },
  { keys: 'f', run: fit },
  { keys: 'c', run: () => (studio.showCandidates = !studio.showCandidates) },
  { keys: 'shift+a', run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { keys: 'i', run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { keys: 'escape', run: () => ((studio.tool = 'select'), (studio.inspectAt = null), (studio.profile = studio.profile?.point ? studio.profile : null), studio.select(null), ia.inspect(null), closeMenu()) },
  { keys: 'delete, backspace', when: () => studio.selected.length > 0, run: () => studio.removeSelected() },
  { keys: 'ctrl+z', run: () => studio.undo() },
  { keys: 'ctrl+y, ctrl+shift+z', run: () => studio.redo() },
  { keys: 'ctrl+enter', when: () => canSimulate.value, run: () => (runDialog.value = true) },
  { keys: 'ctrl+s', inInputs: true, run: () => void life.save() },
  { keys: 'ctrl+a', when: () => studio.stations.length > 0, run: () => { studio.select(null); for (const s of studio.stations) studio.select(s.station_id, 'toggle') } },
  { keys: '[', run: () => ui.togglePanel(SCREEN, 'left') },
  { keys: ']', run: () => ui.togglePanel(SCREEN, 'right') },
  { keys: 'b', run: () => ui.togglePanel(SCREEN, 'bottom') },
  ...[1, 2, 3, 4, 5, 6].map((n) => ({ keys: `digit${n}`, run: () => { const c = studio.selectedCarriers[n - 1]; if (c) studio.carrier = c.id } })),
])
provideCommands(() => [
  { id: 'run', label: t('studio.run.title'), hint: 'Ctrl+Enter', icon: Play, run: () => (runDialog.value = canSimulate.value) },
  { id: 'save', label: t('studio.lifecycle.save'), hint: 'Ctrl+S', icon: Save, run: () => void life.save() },
  { id: 'undo', label: t('studio.undo'), hint: 'Ctrl+Z', icon: Undo2, run: () => studio.undo() },
  ...tools.map((tool) => ({ id: `tool-${tool.id}`, label: `${t('protoA.palette.tool')}: ${t(`studio.tools.${tool.id}`)}`, hint: tool.key, icon: tool.icon, run: () => (studio.tool = tool.id) })),
  ...studio.selectedCarriers.map((c, i) => ({ id: `carrier-${c.id}`, label: `${t('studio.carrier')}: ${ISO}${ghz(c.frequency_hz)} GHz · ${c.label ?? c.id}${PDI}`, hint: String(i + 1), icon: Crosshair, run: () => (studio.carrier = c.id) })),
  ...layers.value.map((l) => ({ id: `layer-${l}`, label: `${t('studio.layer')}: ${t(`studio.layers.${l}`)}`, icon: Layers, run: () => (studio.layer = l) })),
  { id: 'select-all', label: t('protoA.palette.selectAll'), hint: 'Ctrl+A', icon: MousePointer2, run: () => { studio.select(null); for (const s of studio.stations) studio.select(s.station_id, 'toggle') } },
  { id: 'add-centre', label: t('studio.keyboard.addCentre'), hint: 'Shift+A', icon: TowerControl, run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { id: 'inspect-centre', label: t('studio.keyboard.inspectCentre'), hint: 'I', icon: Crosshair, run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { id: 'fit', label: t('studio.tools.fit'), hint: 'F', icon: Maximize2, run: fit },
  { id: 'candidates', label: t('studio.tools.candidatesLabel'), hint: 'C', icon: CircleDot, run: () => (studio.showCandidates = !studio.showCandidates) },
  { id: 'view3d', label: t('studio.view.toggle'), hint: 'P', icon: Box, run: () => (studio.view3d = !studio.view3d) },
  { id: 'preview', label: t('preview.badge'), icon: CommandIcon, run: () => (previewOn.value = !previewOn.value) },
  { id: 'pane-left', label: t('protoA.palette.paneLeft'), hint: '[', icon: PanelLeft, run: () => ui.togglePanel(SCREEN, 'left') },
  { id: 'pane-right', label: t('protoA.palette.paneRight'), hint: ']', icon: PanelRight, run: () => ui.togglePanel(SCREEN, 'right') },
  { id: 'pane-bottom', label: t('protoA.palette.paneBottom'), hint: 'B', icon: PanelBottom, run: () => ui.togglePanel(SCREEN, 'bottom') },
])

const hint = computed(() => {
  if (studio.profile && !studio.profile.point) return t('studio.profile.pickOn', { station: studio.profile.stationId })
  return studio.tool === 'add' || studio.tool === 'move' || studio.tool === 'measure' ? t(`studio.hint.${studio.tool}`) : null
})
const attribution = computed(() => (d.variant.value.includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'))
const runText = computed(() => {
  const r = d.viewedRuns.value.find((x) => x.run_id === d.runId.value)
  return r ? `${stamp(r.created_utc)} · ${r.profile ?? ''} · ${r.backend ?? ''}` : null
})
const carrierText = computed(() => {
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return c ? `${ghz(c.frequency_hz)} GHz` : ''
})

// the scale rail gives the keys' texts way to their swatches on a narrow map
const mapSize = ref({ w: 0, h: 0 })
const narrowMap = computed(() => mapSize.value.w > 0 && mapSize.value.w < 760)
let mapObserver: ResizeObserver | null = null
const mapBox = ref<HTMLElement | null>(null)
watch(mapBox, (el) => {
  mapObserver?.disconnect()
  if (!el) return
  mapObserver = new ResizeObserver(([e]) => e && (mapSize.value = { w: e.contentRect.width, h: e.contentRect.height }))
  mapObserver.observe(el)
})
onBeforeUnmount(() => mapObserver?.disconnect())

const paneLabels = computed(() => ({ left: t('studio.panel.network'), right: t('studio.panel.inspector'), bottom: t('protoA.results.title') }))
const shown = computed(() => results.shownRow.value)
</script>

<template>
  <div class="ia studio" :data-theme-name="ui.theme" data-testid="proto-a">
    <CommandStrip v-model:preview-on="previewOn" :layers="layers" :can-simulate="canSimulate" :running-job="runningJob" :candidates="candidateCount" @simulate="runDialog = true" @fit="fit" />

    <!-- notices about the experiment: one slim row under the strip, never over the map -->
    <div class="studio__notices">
      <div v-if="life.draft.value" class="notice" role="alert" data-testid="draft-banner">
        <span class="notice__mark" aria-hidden="true" />
        <span>{{ t('studio.draft.found', { time: life.draft.value.updated_at.slice(0, 19).replace('T', ' ') }) }}</span>
        <span v-if="life.draftOutdated.value" class="notice__warn">{{ t('studio.draft.outdated') }}</span>
        <button type="button" class="btn btn--sm" data-testid="draft-restore" @click="life.restoreDraft()">{{ t('studio.draft.restore') }}</button>
        <button type="button" class="btn btn--sm btn--ghost" data-testid="draft-discard" @click="life.dropDraft()">{{ t('studio.draft.discard') }}</button>
      </div>
      <div v-if="studio.planPreview.length" class="notice notice--accent" role="status" data-testid="plan-preview-legend" :data-points="studio.planPreview.length">
        <span class="notice__mark" aria-hidden="true" />
        <span class="notice__strong">{{ t('studio.distribute.previewLabel') }}</span>
        <span>{{ t('studio.distribute.previewCounts', previewCounts) }}</span>
      </div>
    </div>

    <DockFrame ref="dock" class="studio__dock" :labels="paneLabels">
      <template #start="{ fold }"><NetworkPane :layers="layers" :candidates="candidateCount" @fold="fold" /></template>
      <template #start-strip>
        <bdi dir="ltr" class="q">{{ studio.stations.filter((s) => s.enabled).length }}/{{ studio.stations.length }}</bdi>
        <span>{{ t('protoA.strip.stationsShort') }}</span>
      </template>

      <div class="mapcol">
        <!-- the map's top rail: what the raster is (left), the map's own controls (end); nothing floats over the map -->
        <div class="rail rail--top" :class="{ 'rail--preview': showPreview }">
          <MapCaption
            v-if="studio.config || studio.view === 'run'"
            :kind="kind"
            :job="runningJob"
            :view="studio.view"
            :run-id="d.runId.value"
            :run-text="runText"
            :foreign="!!d.foreignRun.value"
            :layer="layerName"
            :carrier="carrierText"
            :preview="showPreview ? { state: preview.state.value, latencyMs: preview.latencyMs.value, code: preview.code.value, error: preview.error.value, losRule: preview.info.value?.los_rule ?? null } : null"
            @design="studio.view = 'design'"
          />
          <span class="rail__fill" />
          <span v-if="gridLoading" class="rail__chip" role="status">{{ t('protoA.map.loadingGrid') }}</span>
          <span v-if="gridFailed" class="rail__chip rail__chip--bad" role="alert">{{ t('studio.results.rasterFailed') }}</span>
          <span v-if="d.buildings.isError.value" class="rail__chip rail__chip--bad" role="alert">{{ t('protoA.map.buildingsFailed') }}</span>
          <div class="rail__ctl" role="group" :aria-label="t('map.label')">
            <button type="button" class="ibtn ibtn--sm" :aria-label="t('map.zoomIn')" :title="t('map.zoomIn')" @click="mapRef?.map?.zoomIn()"><Plus :size="14" /></button>
            <button type="button" class="ibtn ibtn--sm" :aria-label="t('map.zoomOut')" :title="t('map.zoomOut')" @click="mapRef?.map?.zoomOut()"><Minus :size="14" /></button>
            <button type="button" class="ibtn ibtn--sm" :aria-label="t('map.north')" :title="t('map.north')" @click="mapRef?.north()"><Compass :size="14" /></button>
            <button type="button" class="ibtn ibtn--sm" :aria-label="t('map.fit')" :title="`${t('map.fit')} (F)`" @click="fit"><Maximize2 :size="13" /></button>
          </div>
        </div>
        <div ref="mapBox" class="studio__map">
          <InstrumentMap
            ref="mapRef"
            view-key="proto-a"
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
            :controls="false"
            @station="onStation"
            @station-context="(id, x, y) => (studio.selected.includes(id) || studio.select(id), (ia.menu.value = { kind: 'station', id, x, y }))"
            @station-moved="onMoved"
            @station-drag="(id, lon, lat) => (dragging = { id, lon, lat })"
            @add="onAdd"
            @inspect="onInspect"
            @building="(id) => ((studio.selectedBuilding = id), id && ia.inspect(null))"
            @cursor="(p) => (cursor = p)"
            @measure="(m) => (measured = m)"
            @context="(lon, lat, x, y) => (ia.menu.value = { kind: 'map', lon, lat, x, y })"
            @view="(v) => (zoom = v.zoom)"
            @ready="(m) => (zoom = m.getZoom())"
          />

          <div v-if="!studio.config && d.area.value && d.experiments.data.value && !d.areaExperiments.value.length" class="studio__centre">
            <FirstRunOffer :area="d.area.value.name" :variant="d.area.value.primary_variant ?? ''" />
          </div>
          <div v-else-if="d.experiments.isError.value" class="studio__centre">
            <div class="empty empty--bad" role="alert">
              <p class="title">{{ t('protoA.map.offlineTitle') }}</p>
              <p class="caption">{{ t('common.offline') }}</p>
              <button type="button" class="btn btn--sm" @click="d.experiments.refetch()">{{ t('common.retry') }}</button>
            </div>
          </div>
          <div v-else-if="!studio.config && (d.experiments.isPending.value || d.experiment.isFetching.value)" class="studio__centre">
            <div class="empty" role="status"><span class="empty__bar" aria-hidden="true" /><p class="caption">{{ t('protoA.map.loadingExperiment') }}</p></div>
          </div>
        </div>
        <!-- the scale rail: the legend docked under the map, never over the result it explains -->
        <div class="rail rail--bottom" :class="{ 'rail--preview': showPreview }">
          <Legend v-if="showPreview && preview.scale.value" :scale="preview.scale.value" :layer="previewLayer" :no-path="noPath" :clamped="preview.clamped.value.low + preview.clamped.value.high > 0" :run-range="false" :narrow="narrowMap" approximate />
          <Legend v-else-if="scale && layerName" :scale="scale" :layer="layerName" :no-path="noPath" :clamped="raster.clamped.value.low + raster.clamped.value.high > 0" :run-range="studio.rangeMode === 'run'" :narrow="narrowMap" />
          <span v-else class="caption">{{ t('protoA.legend.none') }}</span>
        </div>
      </div>

      <template #bottom="{ fold }"><ResultsPane @fold="fold" /></template>
      <template #bottom-strip>
        <span class="bstrip">
          <ClassBadge v-if="results.classification.value" :result="results.classification.value.result" :label="results.classification.value.label" size="sm" />
          <template v-if="shown?.network">
            <span class="bstrip__item"><span class="sw" :style="{ background: shown.color }" /><Val :value="ghz(shown.frequency_hz)" unit="GHz" /></span>
            <span class="bstrip__item"><span class="legend">{{ t('studio.results.coverage') }}</span><Val :value="pct(shown.network.coverage_fraction)" unit="%" /></span>
            <span class="bstrip__item"><span class="legend">{{ t('protoA.results.sinrMed') }}</span><Val :value="db(shown.network.sinr_db_median)" unit="dB" /></span>
            <span class="bstrip__item"><span class="legend">{{ t('protoA.results.rateP5') }}</span><Val :value="mbps(shown.network.rate_p5_bps)" unit="Mbit/s" /></span>
          </template>
          <span v-else-if="shown" class="caption">{{ results.stateText(shown) }}</span>
          <span v-if="results.stale.value" class="tag tag--warn">{{ t('protoA.caption.stale') }}</span>
        </span>
      </template>

      <template #end="{ fold }"><InspectorPane :cell="cell" :grid="grid.data.value ?? null" :source="source" :layers="layers" :stale="stale" @fold="fold" @zoom="(lon, lat) => mapRef?.flyTo(lon, lat)" /></template>
      <template #end-strip>
        <span v-if="studio.selection.length">{{ studio.selection.length === 1 ? studio.primary : t('protoA.status.selected', { n: studio.selection.length }) }}</span>
        <span v-else>{{ t('protoA.inspector.kind.experiment') }}</span>
      </template>
    </DockFrame>

    <StatusLine :variant="d.variant.value" :cursor="cursor" :measured="measured" :hint="hint" :selected="studio.selection.length" :zoom="zoom" />

    <!-- context menu: a station (list or map) or a map point -->
    <v-menu :model-value="!!ia.menu.value" :target="ia.menu.value ? [ia.menu.value.x, ia.menu.value.y] : undefined" location="bottom start" @update:model-value="(v) => !v && closeMenu()">
      <div v-if="ia.menu.value" class="ia pop" role="menu" data-testid="context-menu">
        <template v-if="menuStation">
          <div class="pop__head"><bdi dir="ltr" class="id">{{ studio.selection.length > 1 ? studio.selected.join(' · ') : menuStation.station_id }}</bdi></div>
          <button type="button" role="menuitem" class="pop__item" @click="act(() => toggleStation(menuStation!.station_id))"><Power :size="13" /><span class="pop__main">{{ menuStation.enabled ? t('protoA.menu.switchOff') : t('protoA.menu.switchOn') }}</span></button>
          <button v-if="menuStation.carriers == null" type="button" role="menuitem" class="pop__item" @click="act(() => void actions.stationCarrier(menuStation!.station_id, 'own'))"><Layers :size="13" /><span class="pop__main">{{ t('protoA.menu.own') }}</span></button>
          <button v-else type="button" role="menuitem" class="pop__item" @click="act(() => void actions.stationCarrier(menuStation!.station_id, 'one_set'))"><Layers :size="13" /><span class="pop__main">{{ t('protoA.menu.oneSet') }}</span></button>
          <button type="button" role="menuitem" class="pop__item" @click="act(() => (studio.profile = { stationId: menuStation!.station_id, point: null }))"><Spline :size="13" /><span class="pop__main">{{ t('studio.profile.open') }}</span></button>
          <button type="button" role="menuitem" class="pop__item" :disabled="!menuPos" @click="act(() => menuPos && mapRef?.flyTo(menuPos[0], menuPos[1]))"><Crosshair :size="13" /><span class="pop__main">{{ t('protoA.sheet.zoomTo') }}</span></button>
          <button type="button" role="menuitem" class="pop__item" :disabled="!menuPos" @click="act(() => menuPos && copyCoordinates(menuPos[1], menuPos[0]))"><Copy :size="13" /><span class="pop__main">{{ t('studio.context.copy') }}</span></button>
          <hr class="pop__rule" />
          <button type="button" role="menuitem" class="pop__item pop__item--danger" @click="act(() => studio.removeSelected())"><Trash2 :size="13" /><span class="pop__main">{{ studio.selection.length > 1 ? t('studio.bulk.remove', { n: studio.selection.length }) : t('studio.station.remove') }}</span><kbd>Del</kbd></button>
        </template>
        <template v-else-if="ia.menu.value.kind === 'map' && ia.menu.value.lon !== undefined">
          <div class="pop__head"><bdi dir="ltr" class="q">{{ ia.menu.value.lat!.toFixed(5) }}°N {{ ia.menu.value.lon.toFixed(5) }}°E</bdi></div>
          <button type="button" role="menuitem" class="pop__item" :disabled="!studio.config" @click="act(() => void onAdd(ia.menu.value!.lon!, ia.menu.value!.lat!))"><TowerControl :size="13" /><span class="pop__main">{{ t('studio.context.add') }}</span></button>
          <button type="button" role="menuitem" class="pop__item" @click="act(() => onInspect(ia.menu.value!.lon!, ia.menu.value!.lat!))"><Crosshair :size="13" /><span class="pop__main">{{ t('studio.context.inspect') }}</span><kbd>I</kbd></button>
          <button type="button" role="menuitem" class="pop__item" @click="act(() => ((studio.tool = 'measure'), mapRef?.measureFrom(ia.menu.value!.lon!, ia.menu.value!.lat!)))"><Ruler :size="13" /><span class="pop__main">{{ t('studio.context.measure') }}</span><kbd>M</kbd></button>
          <button type="button" role="menuitem" class="pop__item" @click="act(() => copyCoordinates(ia.menu.value!.lat!, ia.menu.value!.lon!))"><Copy :size="13" /><span class="pop__main">{{ t('studio.context.copy') }}</span></button>
        </template>
      </div>
    </v-menu>

    <Palette />
    <SimulateDialog v-model:open="runDialog" @started="onStarted" @failed="(m) => ia.say(m, true)" />
    <ConflictDialog />
    <div v-if="ia.toast.value" class="toast" :class="{ 'toast--bad': ia.toast.value.error }" :role="ia.toast.value.error ? 'alert' : 'status'" data-testid="snack">
      <span>{{ ia.toast.value.text }}</span>
      <button type="button" class="ibtn ibtn--sm" :aria-label="t('common.close')" @click="ia.toast.value = null">×</button>
    </div>
  </div>
</template>

<style scoped>
.studio {
  display: grid;
  grid-template-rows: auto auto minmax(0, 1fr) auto;
  block-size: 100dvh;
  min-inline-size: 0;
  overflow: hidden;
}
.studio__dock {
  min-block-size: 0;
}
.mapcol {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-rows: 30px minmax(0, 1fr) 34px;
}
.studio__map {
  position: relative;
  min-block-size: 0;
  overflow: hidden;
  background: rgb(var(--v-theme-map-background));
}
/* rails: the map's docked caption (top) and scale (bottom), so nothing but marks and the map's own text sits over it */
.rail {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  padding-inline: 0 6px;
  background: rgb(var(--v-theme-surface));
  overflow: hidden;
}
.rail--top {
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.rail--bottom {
  padding-inline: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.rail--bottom.rail--preview {
  background: repeating-linear-gradient(135deg, color-mix(in srgb, rgb(var(--v-theme-warning)) 10%, transparent) 0 6px, transparent 6px 12px), rgb(var(--v-theme-surface));
}
.rail__fill {
  flex: 1;
}
.rail__chip {
  flex: none;
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
}
.rail__chip--bad {
  color: rgb(var(--v-theme-error));
}
.rail__ctl {
  display: flex;
  flex: none;
  gap: 1px;
  padding-inline-start: 6px;
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.studio__centre {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  pointer-events: none;
}
.studio__centre > * {
  pointer-events: auto;
}
.empty {
  display: grid;
  justify-items: center;
  gap: 6px;
  max-inline-size: 360px;
  padding: 14px 18px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface));
  text-align: center;
}
.empty--bad {
  border-color: rgb(var(--v-theme-error));
}
.empty__bar {
  inline-size: 120px;
  block-size: 2px;
  background: linear-gradient(90deg, transparent, rgb(var(--v-theme-primary)), transparent) 0 0 / 50% 100% no-repeat rgb(var(--v-theme-border));
  animation: sweep 1.2s linear infinite;
}
@keyframes sweep {
  from {
    background-position: -60px 0;
  }
  to {
    background-position: 180px 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .empty__bar {
    animation: none;
  }
}
.notice {
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 28px;
  padding-inline: 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  background: color-mix(in srgb, rgb(var(--v-theme-stale)) 8%, transparent);
  font-size: var(--ia-fs-caption);
}
.notice--accent {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 8%, transparent);
}
.notice__mark {
  inline-size: 3px;
  align-self: stretch;
  margin-block: 5px;
  background: rgb(var(--v-theme-stale));
}
.notice--accent .notice__mark {
  background: rgb(var(--v-theme-primary));
}
.notice__warn {
  color: rgb(var(--v-theme-warning));
}
.notice__strong {
  font-weight: 600;
}
.bstrip {
  display: flex;
  align-items: center;
  gap: 16px;
  min-inline-size: 0;
  overflow: hidden;
}
.bstrip__item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.bstrip__item .q {
  color: rgb(var(--v-theme-ink));
}
.toast {
  position: fixed;
  inset-block-end: 32px;
  inset-inline-end: 12px;
  z-index: 3000;
  display: flex;
  align-items: center;
  gap: 8px;
  max-inline-size: 460px;
  padding: 6px 6px 6px 12px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-inline-start: 3px solid rgb(var(--v-theme-success));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface-bright));
  font-size: var(--ia-fs-caption);
}
.toast--bad {
  border-inline-start-color: rgb(var(--v-theme-error));
}
</style>
