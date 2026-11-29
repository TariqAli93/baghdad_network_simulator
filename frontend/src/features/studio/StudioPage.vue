<script setup lang="ts">
/**
 * The Simulation Studio (Phase 3): edit an experiment configuration on the map and in its panels, save it through
 * the core (with conflict detection and drafts), see results as you edit (evaluated by the backend from the path-gain
 * cache when every trace exists, else stale or "not simulated"), and simulate (a job; progress and the finished run
 * through the event stream). Nothing scientific is computed here.
 */
import { Box, CircleDot, Copy, Crosshair, Gauge, Maximize2, MousePointer2, Move, Play, Ruler, Square, TowerControl } from '@lucide/vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useTheme } from 'vuetify'

import { onStreamEvent } from '@/api/events'
import { listRuleRoofs } from '@/api/generated/experiments/experiments'
import { getListJobsQueryKey, useListJobs } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import StudioMap, { type MapTool, type StationMarker } from '@/features/map/StudioMap.vue'
import { PREVIEW_LAYERS, usePreview, type DragPosition, type PreviewConfig, type PreviewLayer } from '@/features/preview/preview'
import PreviewBadge from '@/features/preview/PreviewBadge.vue'
import ConflictDialog from '@/features/studio/ConflictDialog.vue'
import { cellAt, pendingRunReady, useGrid, useStudioData, type GridSource } from '@/features/studio/data'
import { ACTIVE_JOB, provideDesign } from '@/features/studio/design'
import ExperimentBar from '@/features/studio/ExperimentBar.vue'
import FirstRunOffer from '@/features/studio/FirstRunOffer.vue'
import InspectorPanel from '@/features/studio/InspectorPanel.vue'
import { provideLifecycle } from '@/features/studio/lifecycle'
import MapLegend from '@/features/studio/MapLegend.vue'
import { usePointOverlay, type OverlayPoint } from '@/features/studio/overlay'
import NetworkPanel from '@/features/studio/NetworkPanel.vue'
import { usePlacement } from '@/features/studio/placement'
import ResultsDrawer from '@/features/studio/ResultsDrawer.vue'
import ResultState from '@/features/studio/ResultState.vue'
import RunProgress from '@/features/studio/RunProgress.vue'
import SimulateDialog from '@/features/studio/SimulateDialog.vue'
import { onCarrier, useStudioStore } from '@/features/studio/store'
import { useStudioReasons } from '@/features/studio/useReasons'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const design = provideDesign()
const reasons = useStudioReasons(design)
const life = provideLifecycle()
const d = useStudioData()
const queryClient = useQueryClient()
const active = useScreenActive()
const route = useRoute()
const theme = useTheme()
const router = useRouter()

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
  [pendingRun, () => studio.saved?.config.experiment_id ?? null, () => d.experiments.data.value,
    () => (studio.experimentId ? d.experiment.isError.value : d.experiments.isError.value)] as const,
  ([run, loaded, list, failed]) => {
    if (!run || !pendingRunReady({ experimentId: studio.experimentId, loaded, listed: list?.length, failed })) return
    studio.runId = run
    studio.view = 'run'
    pendingRun.value = null
  },
  { immediate: true },
)

const cursor = ref<{ lon: number; lat: number } | null>(null)
const mapRef = ref<InstanceType<typeof StudioMap> | null>(null)
const ctx = ref<{ lon: number; lat: number; x: number; y: number } | null>(null)
const measured = ref<number | null>(null)
const runDialog = ref(false)
const snack = ref<{ text: string; error?: boolean } | null>(null)

function copyCoordinates(): void {
  if (!ctx.value) return
  void navigator.clipboard?.writeText(`${ctx.value.lat.toFixed(6)}, ${ctx.value.lon.toFixed(6)}`)
  ctx.value = null
}

// ------------------------------------------------------------------ the experiment's newest job (event-driven list)
const jobs = useListJobs({ limit: 20 })
const job = computed<Job | null>(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId) ?? null)
const runningJob = computed(() => (job.value && ACTIVE_JOB.has(job.value.state) ? job.value : null))
const started = ref<string | null>(null)
const stop = onStreamEvent((e) => {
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
      snack.value = { text: t('studio.run.completed', { run: p.output_run }) }
    }
  } else if (p.to === 'failed' && e.entity_id === started.value) snack.value = { text: t('studio.run.failed', { error: p.error ?? '' }), error: true }
  else if (p.to === 'cancelled' && e.entity_id === started.value) snack.value = { text: t('studio.run.cancelled') }
})
onBeforeUnmount(stop)

function onStarted(j: Job, known: boolean): void {
  started.value = j.job_id
  snack.value = { text: known ? t('studio.run.already') : j.state === 'queued' ? t('studio.run.queued') : t('studio.run.started') }
  void queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
}

// ------------------------------------------------------------------ result of the shown carrier
const kind = computed(() => design.kind(runningJob.value))
const source = computed<GridSource | null>(() => {
  if (studio.view === 'run') return d.runId.value ? { kind: 'run', id: d.runId.value } : null
  return design.shown.value ? { kind: 'evaluation', id: design.shown.value.evaluation_id } : null
})
const stale = computed(() => studio.view === 'design' && !!design.shown.value && !design.current.value)
const layers = computed(() => (studio.view === 'run' ? (d.runCarrier.value?.layers ?? []) : (design.shown.value?.layers ?? [])))
const layerName = computed(() => (layers.value.includes(studio.layer) ? studio.layer : null))
const grid = useGrid(source, computed(() => studio.carrier), layerName)

// ------------------------------------------------------------------ approximate preview (never a result)
// TR 38.901 + footprint blockage while stations are placed (bns.analysis.approximate): shown on the map with its
// badge only, never in the inspector, the results drawer, metrics or comparisons.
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
const raster = useRasterImage(
  computed(() => grid.data.value ?? null),
  scale,
  computed(() => d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3'),
  opacity,
)
const rasterLayer = computed(() => (raster.url.value && grid.data.value ? { url: raster.url.value, corners: grid.data.value.meta.corners_wgs84 as [number, number][], opacity: opacity.value } : null))
const mapRaster = computed(() => (showPreview.value ? preview.rasterLayer.value : rasterLayer.value))
const classification = computed(() => (studio.view === 'run' ? (d.run.data.value?.classification ?? null) : (design.validation.value?.classification ?? null)))

// ------------------------------------------------------------------ stations on the map
const scenarioColor = computed(() => {
  const colors = (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return colors[c?.preset ?? c?.id ?? ''] ?? '#4146c8'
})
/** a saved run's own stations (its recorded positions; sector wedges only where the run recorded bearings) */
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
    // the sector bearings the core gives this station on the carrier (Station.bearings_deg, from the validation)
    const derived = design.validation.value?.stations.find((x) => x.station_id === s.station_id)
    const core = derived?.on_carriers.find((c) => c.carrier_id === studio.carrier)?.bearings_deg ?? []
    const sectors = v && studio.showSectors ? core.map((b) => ({ bearingDeg: b, color: scenarioColor.value })) : []
    return [{ id: s.station_id, label: s.station_id, lon: p[0], lat: p[1], enabled: !!v, hypothetical: s.mount !== 'rooftop', sectors, color: siteColors[i % siteColors.length]! }]
  })
})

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
function fit(): void {
  mapRef.value?.fitArea()
}

// ------------------------------------------------------------------ inspection, placement
const cell = computed(() => (grid.data.value && studio.inspectAt ? cellAt(grid.data.value.meta, studio.inspectAt.lon, studio.inspectAt.lat) : null))
function onInspect(lon: number, lat: number): void {
  // the line-of-sight profile (A11) waits for its point: this click picks it (the station stays selected)
  if (studio.profile && !studio.profile.point) {
    studio.profile = { ...studio.profile, point: { lon, lat } }
    return
  }
  studio.select(null)
  studio.inspectAt = { lon, lat }
}

// the preview layer: the distribution suggestion (U5) and the profile's picked point (A11), never stations
const overlayPoints = computed<OverlayPoint[]>(() => [
  ...studio.planPreview,
  ...(studio.profile?.point ? [{ ...studio.profile.point, kind: 'profile' as const, id: studio.profile.stationId }] : []),
])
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
    return { accent: c.secondary ?? '#c47a00', muted: c['ink-3'] ?? '#888', ink: c.ink ?? '#222' }
  },
)
const placement = usePlacement()
watch(raster.error, (e) => e && (snack.value = { text: `${t('studio.results.rasterFailed')} (${e})`, error: true }))
watch(placement.message, (m) => {
  if (m) snack.value = { text: m, error: true }
  placement.message.value = null
})
watch(life.message, (m) => {
  if (m) snack.value = { text: t(m.text, m.params ?? {}), error: m.error }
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

const canSimulate = computed(() => !!studio.config && studio.selectedCarriers.length > 0 && studio.stations.some((s) => s.enabled) && !design.errors.value.length)

// ------------------------------------------------------------------ keyboard and commands
const tools: { id: MapTool; key: string; icon: typeof MousePointer2 }[] = [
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
  { keys: 'shift+a', run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { keys: 'i', run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { keys: 'escape', run: () => ((studio.tool = 'select'), (studio.inspectAt = null), (studio.profile = studio.profile?.point ? studio.profile : null), studio.select(null)) },
  { keys: 'delete, backspace', when: () => studio.selected.length > 0, run: () => studio.removeSelected() },
  { keys: 'ctrl+z', run: () => studio.undo() },
  { keys: 'ctrl+y, ctrl+shift+z', run: () => studio.redo() },
  { keys: 'ctrl+enter', when: () => canSimulate.value, run: () => (runDialog.value = true) },
  { keys: 'ctrl+s', inInputs: true, run: () => void life.save() },
  { keys: '[', run: () => ui.togglePanel('studio', 'left') },
  { keys: ']', run: () => ui.togglePanel('studio', 'right') },
  { keys: 'b', run: () => ui.togglePanel('studio', 'bottom') },
  ...[1, 2, 3, 4, 5].map((n) => ({ keys: `digit${n}`, run: () => { const c = studio.selectedCarriers[n - 1]; if (c) studio.carrier = c.id } })),
])
provideCommands(() => [
  { id: 'fit', label: t('studio.tools.fit'), hint: 'F', icon: Maximize2, run: fit },
  { id: 'candidates', label: t('studio.tools.candidatesLabel'), hint: 'C', icon: CircleDot, run: () => (studio.showCandidates = !studio.showCandidates) },
  ...tools.map((tool) => ({ id: `tool-${tool.id}`, label: t(`studio.tools.${tool.id}`), hint: tool.key, icon: tool.icon, run: () => (studio.tool = tool.id) })),
  { id: 'view3d', label: t('studio.view.toggle'), hint: 'P', icon: Box, run: () => (studio.view3d = !studio.view3d) },
  { id: 'add-centre', label: t('studio.keyboard.addCentre'), hint: 'Shift+A', icon: TowerControl, run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { id: 'inspect-centre', label: t('studio.keyboard.inspectCentre'), hint: 'I', icon: Crosshair, run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { id: 'save', label: t('studio.lifecycle.save'), hint: 'Ctrl+S', icon: Copy, run: () => void life.save() },
  { id: 'run', label: t('studio.run.title'), hint: 'Ctrl+Enter', icon: Play, run: () => (runDialog.value = canSimulate.value) },
  ...studio.selectedCarriers.map((c, i) => ({ id: `carrier-${c.id}`, label: `${t('studio.carrier')}: ${(c.frequency_hz / 1e9).toFixed(2)} GHz`, hint: String(i + 1), icon: Crosshair, run: () => (studio.carrier = c.id) })),
])

const hint = computed(() => (studio.tool === 'add' || studio.tool === 'move' || studio.tool === 'measure' ? t(`studio.hint.${studio.tool}`) : null))
const attribution = computed(() => (d.variant.value.includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'))
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2" data-testid="studio-toolbar">
        <!-- the experiment name truncates first; below that the tools scroll sideways (never painted over each other) and
             Simulate stays in view -->
        <div class="studio-toolbar__scroll tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2" data-testid="studio-toolbar-scroll">
          <ExperimentBar :experiments="d.areaExperiments.value" />
          <v-divider vertical class="tw:my-2" />
          <v-btn-toggle v-model="studio.tool" mandatory :aria-label="t('studio.tools.label')" class="tw:shrink-0">
            <v-btn v-for="tool in tools" :key="tool.id" :value="tool.id" :title="`${t(`studio.tools.${tool.id}`)} (${tool.key})`" :aria-label="t(`studio.tools.${tool.id}`)" min-width="32" height="28" :data-testid="`tool-${tool.id}`">
              <component :is="tool.icon" :size="15" />
            </v-btn>
          </v-btn-toggle>
          <v-divider vertical class="tw:my-2" />
          <div class="tw:flex tw:shrink-0 tw:items-center tw:gap-1" role="radiogroup" :aria-label="t('studio.carrier')">
            <button
              v-for="(c, i) in studio.selectedCarriers"
              :key="c.id"
              type="button"
              role="radio"
              :aria-checked="studio.carrier === c.id"
              class="band tw:flex tw:h-7 tw:shrink-0 tw:items-center tw:gap-1 tw:rounded-control tw:px-1.5 tw:text-xs"
              :class="{ 'band--on': studio.carrier === c.id }"
              :style="{ '--band': (d.presentation.data.value?.scenario_colors as Record<string, string> | undefined)?.[c.preset ?? c.id] ?? '#888' }"
              :title="`${c.label ?? c.id} · ${i + 1}`"
              :data-carrier="c.id"
              @click="studio.carrier = c.id"
            >
              <span class="band__swatch" aria-hidden="true" />
              <bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }}</bdi>
            </button>
            <span class="tw:shrink-0 tw:text-2xs tw:text-ink-3">GHz</span>
          </div>
          <div class="tw:flex tw:shrink-0">
            <ToolbarSelect
              v-model="studio.layer"
              :options="layers.map((l) => ({ title: t(`studio.layers.${l}`), value: l }))"
              :label="t('studio.layer')"
              max-width="12rem"
              compact
            />
          </div>
          <v-btn
            :variant="previewOn ? 'flat' : 'text'"
            :color="previewOn ? 'secondary' : undefined"
            :prepend-icon="Gauge"
            height="28"
            class="tw:shrink-0"
            :aria-pressed="previewOn"
            :title="t('preview.note')"
            data-testid="preview-toggle"
            @click="previewOn = !previewOn"
          >
            {{ t('preview.badge') }}
          </v-btn>
          <v-btn icon size="small" variant="text" height="28" :title="`${t('studio.tools.fit')} (F)`" :aria-label="t('studio.tools.fit')" data-testid="tool-fit" @click="fit"><Maximize2 :size="15" /></v-btn>
          <v-btn
            icon
            size="small"
            :variant="studio.showCandidates ? 'flat' : 'text'"
            :color="studio.showCandidates ? 'secondary' : undefined"
            height="28"
            :aria-pressed="studio.showCandidates"
            :title="`${t('studio.tools.candidates', { n: ruleRoofs.data.value?.candidates.length ?? '…' })} (C)`"
            :aria-label="t('studio.tools.candidatesLabel')"
            data-testid="toggle-candidates"
            :data-count="candidates.length"
            @click="studio.showCandidates = !studio.showCandidates"
          >
            <CircleDot :size="15" />
          </v-btn>
          <v-btn-toggle v-model="studio.view3d" mandatory class="tw:shrink-0" :aria-label="t('studio.view.toggle')">
            <v-btn :value="false" min-width="34" height="28" :title="`${t('studio.view.2d')} (P)`"><Square :size="14" /></v-btn>
            <v-btn :value="true" min-width="34" height="28" :title="`${t('studio.view.3d')} (P)`"><Box :size="14" /></v-btn>
          </v-btn-toggle>
        </div>
        <ExplainedAction :reason="reasons.simulate.value">
          <v-btn color="primary" :prepend-icon="Play" :disabled="!canSimulate" class="tw:shrink-0" :title="`${t('studio.run.button')} (Ctrl+Enter)`" data-testid="simulate" @click="runDialog = true">
            {{ t('studio.run.button') }}
          </v-btn>
        </ExplainedAction>
      </div>
    </Teleport>

    <Teleport v-if="active" to="#status-slot" defer>
      <span v-if="cursor" class="tw:flex tw:gap-2">
        <span>{{ t('studio.cursor') }}</span>
        <bdi dir="ltr" class="num mono">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
      </span>
      <span v-if="measured !== null" class="tw:text-accent"><Qty :value="measured.toFixed(1)" unit="m" /></span>
      <span v-if="studio.view === 'run' && d.run.data.value" class="tw:truncate">
        {{ t('studio.results.from') }} <bdi dir="ltr" class="mono">{{ d.run.data.value.run_id }}</bdi>
      </span>
    </Teleport>

    <WorkspaceLayout screen="studio">
      <template #start><NetworkPanel /></template>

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
        @station="(id, additive) => studio.select(id, additive ? 'toggle' : 'replace')"
        @station-moved="onMoved"
        @station-drag="(id, lon, lat) => (dragging = { id, lon, lat })"
        @add="onAdd"
        @inspect="onInspect"
        @building="(id) => (studio.selectedBuilding = id)"
        @cursor="(p) => (cursor = p)"
        @measure="(m) => (measured = m)"
        @context="(lon, lat, x, y) => (ctx = { lon, lat, x, y })"
      />
      <v-menu :model-value="!!ctx" :target="ctx ? [ctx.x, ctx.y] : undefined" location="bottom start" @update:model-value="(v) => !v && (ctx = null)">
        <v-list density="compact" class="tw:border tw:border-line tw:py-1" min-width="220">
          <v-list-subheader v-if="ctx"><bdi dir="ltr" class="num mono">{{ ctx.lat.toFixed(5) }}°N {{ ctx.lon.toFixed(5) }}°E</bdi></v-list-subheader>
          <v-list-item min-height="30" :prepend-icon="TowerControl" :title="t('studio.context.add')" @click="ctx && onAdd(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item min-height="30" :prepend-icon="Crosshair" :title="t('studio.context.inspect')" @click="ctx && onInspect(ctx.lon, ctx.lat); ctx = null" />
          <v-list-item min-height="30" :prepend-icon="Ruler" :title="t('studio.context.measure')" @click="ctx && ((studio.tool = 'measure'), mapRef?.measureFrom(ctx.lon, ctx.lat)); ctx = null" />
          <v-list-item min-height="30" :prepend-icon="Copy" :title="t('studio.context.copy')" @click="copyCoordinates" />
        </v-list>
      </v-menu>

      <div class="overlay tw:pointer-events-none tw:absolute tw:inset-x-3 tw:top-3 tw:flex tw:flex-wrap tw:items-start tw:gap-2">
        <ResultState v-if="studio.view === 'design'" class="tw:pointer-events-auto" :kind="kind" :job="runningJob" />
        <RunProgress v-if="runningJob" class="tw:pointer-events-auto tw:w-80" :job="runningJob" />
        <FirstRunOffer v-if="!studio.config && d.area.value && d.experiments.data.value && !d.areaExperiments.value.length" class="tw:pointer-events-auto" :area="d.area.value.name" :variant="d.area.value.primary_variant ?? ''" />
        <PreviewBadge
          v-if="showPreview"
          class="tw:pointer-events-auto"
          :state="preview.state.value"
          :latency-ms="preview.latencyMs.value"
          :code="preview.code.value"
          :error="preview.error.value"
          :los-rule="preview.info.value?.los_rule ?? null"
          data-testid="preview-badge"
        />
        <!-- the saved run being shown (Phase 3 had it as the v-else of the preview badge: shown in design view too) -->
        <div v-if="studio.view === 'run'" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs" data-testid="run-banner">
          {{ t('studio.result.run') }} · <bdi dir="ltr" class="mono">{{ d.runId.value }}</bdi>
          <span v-if="d.foreignRun.value" class="tw:ms-1 tw:text-warn" data-testid="foreign-run">{{ t('studio.result.foreignRun') }}</span>
          <button type="button" class="tw:ms-2 tw:underline" @click="studio.view = 'design'">{{ t('studio.result.showDesign') }}</button>
        </div>
        <div v-if="classification" class="tw:pointer-events-auto tw:flex tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs">
          <ClassificationBadge :result="classification.result" :label="classification.label" />
        </div>
        <div v-if="life.draft.value" class="tw:pointer-events-auto tw:flex tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-stale/50 tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs" role="alert" data-testid="draft-banner">
          <span>{{ t('studio.draft.found', { time: life.draft.value.updated_at.slice(0, 19).replace('T', ' ') }) }}</span>
          <span v-if="life.draftOutdated.value" class="tw:text-stale">{{ t('studio.draft.outdated') }}</span>
          <v-btn size="x-small" variant="outlined" data-testid="draft-restore" @click="life.restoreDraft()">{{ t('studio.draft.restore') }}</v-btn>
          <v-btn size="x-small" variant="text" data-testid="draft-discard" @click="life.dropDraft()">{{ t('studio.draft.discard') }}</v-btn>
        </div>
        <div v-if="studio.planPreview.length" class="tw:pointer-events-auto tw:flex tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-secondary/60 tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs" role="status" data-testid="plan-preview-legend" :data-points="studio.planPreview.length">
          <span class="tw:font-semibold">{{ t('studio.distribute.previewLabel') }}</span>
          <span>{{ t('studio.distribute.previewCounts', previewCounts) }}</span>
        </div>
        <div v-if="studio.profile && !studio.profile.point" class="tw:pointer-events-auto tw:rounded-panel tw:bg-ink tw:px-2.5 tw:py-1 tw:text-2xs tw:text-surface" role="status" data-testid="profile-pick-hint">
          {{ t('studio.profile.pickOn', { station: studio.profile.stationId }) }}
        </div>
        <div v-if="hint" class="tw:pointer-events-auto tw:ms-auto tw:me-12 tw:rounded-panel tw:bg-ink tw:px-2.5 tw:py-1 tw:text-2xs tw:text-surface">{{ hint }}</div>
      </div>
      <MapLegend v-if="showPreview && preview.scale.value" class="tw:absolute tw:bottom-3 tw:start-3" :scale="preview.scale.value" :layer="previewLayer" :no-path="d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3'" :clamped="preview.clamped.value.low + preview.clamped.value.high > 0" :run-range="false" />
      <MapLegend v-else-if="scale && layerName" class="tw:absolute tw:bottom-3 tw:start-3" :scale="scale" :layer="layerName" :no-path="d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3'" :clamped="raster.clamped.value.low + raster.clamped.value.high > 0" :run-range="studio.rangeMode === 'run'" />

      <template #end><InspectorPanel :cell="cell" :grid="grid.data.value ?? null" :source="source" :layers="layers" :stale="stale" /></template>
      <template #bottom><ResultsDrawer /></template>
    </WorkspaceLayout>

    <SimulateDialog v-model:open="runDialog" @started="onStarted" @failed="(m) => (snack = { text: m, error: true })" />
    <ConflictDialog />
    <v-snackbar :model-value="!!snack" :color="snack?.error ? 'error' : undefined" data-testid="snack" @update:model-value="snack = null">{{ snack?.text }}</v-snackbar>
  </div>
</template>

<style scoped>
.studio-toolbar__scroll {
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
}
.band {
  color: rgb(var(--v-theme-ink-2));
  border: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-surface));
}
.band:hover {
  border-color: rgb(var(--v-theme-border-strong));
}
.band--on {
  color: rgb(var(--v-theme-ink));
  border-color: var(--band);
  box-shadow: inset 0 -2px 0 var(--band);
}
.band__swatch {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 2px;
  background: var(--band);
}
</style>
