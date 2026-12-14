<script setup lang="ts">
/**
 * Network Planning (spec v2.1 §2, screen 4) in Atlas: the map runs edge to edge and the recorded SINR-greedy site plans
 * (scripts/plan_sites.py) float over it as sheets — the plans and their result per band at the reading start, the
 * planning tools (greedy curve and steps, selection history, sites vs frequency, re-evaluation from the cache, the
 * genetic algorithm, the line-of-sight profile) along the bottom, the legend (layer and band) at the free map's corner.
 * The map shows the plan's candidate roofs, the sites selected for the chosen band in selection order, and the run's
 * own planning grid (covered, uncovered, SINR, serving site) or a re-evaluation from the cache. A click (or I at the
 * map centre) inspects one cell and sets the profile's receiver point. The toolbar opens the planning tools that edit
 * an experiment's design in the Simulation Studio (studioLink.ts). The site count is a sufficient set found by a
 * heuristic, never a minimum.
 */
import { Box, CircleDot, Play, Sparkles, Waypoints, Wrench } from '@lucide/vue'
import type { Map as MlMap } from 'maplibre-gl'
import { computed, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListBuildings } from '@/api/generated/study-areas/study-areas'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Segmented from '@/components/Segmented.vue'
import Sheet from '@/components/Sheet.vue'
import { useSheetState } from '@/components/sheets'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts, type Shortcut } from '@/composables/shortcuts'
import { readCell } from '@/features/analysis/cell'
import { scaleFor, useRasterImage, type Scale } from '@/features/map/raster'
import RampLegend from '@/features/map/RampLegend.vue'
import StudioMap, { type MapInsets, type StationMarker } from '@/features/map/StudioMap.vue'
import PlanDrawer from '@/features/planning/PlanDrawer.vue'
import PlanPanel from '@/features/planning/PlanPanel.vue'
import { usePlanGrid, usePlanningData, type PlanGridSource } from '@/features/planning/data'
import { usePlanningStore, type DrawerTab, type PlanLayer } from '@/features/planning/store'
import { usePlanInStudio } from '@/features/planning/studioLink'
import { cellAt } from '@/features/studio/data'
import { attributionFor, toFeatureCollection } from '@/features/study-area/data'
import { ghz, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const store = usePlanningStore()
const d = usePlanningData()
/** PlanPanel's empty state (loaded, no plan of this project) shows "Plan sites" and "Approximate" itself */
const planActionsInPanel = computed(() => !d.plans.isLoading.value && !d.plans.error.value && !d.areaPlans.value.length)
const planInStudio = usePlanInStudio()

const cursor = ref<{ lon: number; lat: number } | null>(null)
const map = shallowRef<MlMap | null>(null)
const mapRef = ref<InstanceType<typeof StudioMap> | null>(null)

// keep the chosen band when the plan changes (bands are the same five scenarios), else the first band
watch(
  () => d.plan.value,
  (p) => {
    if (p && !p.bands.some((b) => b.scenario_id === store.band)) store.band = p.bands[0]?.scenario_id ?? null
    store.selectedSite = null
    store.reevaluationId = null
    store.showReevaluation = false
  },
  { immediate: true },
)

// ------------------------------------------------------------------ buildings of the plan's variant
// the plan's own variant; without a plan, the project's default variant
const mapArea = computed(() => d.plan.value?.area ?? d.area.value?.name ?? '')
const mapVariant = computed(() => d.plan.value?.variant ?? d.area.value?.primary_variant ?? '')
const buildings = useListBuildings(mapArea, mapVariant, { query: { enabled: computed(() => !!mapArea.value && !!mapVariant.value), staleTime: Infinity, gcTime: 30 * 60_000 } })
const featureCollection = computed(() => (buildings.data.value ? toFeatureCollection(buildings.data.value) : null))

// ------------------------------------------------------------------ the run's planning grid
// final maps of the plan (bns.app.planning.final_layer: uncovered as the core defines it), or a re-evaluation
const LAYERS: PlanLayer[] = ['covered', 'uncovered', 'sinr_db', 'serving_site']
const available = computed(() => LAYERS.filter((l) => d.runCarrier.value?.layers.includes(l === 'uncovered' ? 'covered' : l)))
const layerName = computed(() => (store.layer !== 'none' && available.value.includes(store.layer) ? store.layer : null))
const showingReevaluation = computed(() => store.showReevaluation && !!store.reevaluationId)
const gridSource = computed<PlanGridSource | null>(() => {
  if (!layerName.value) return null
  if (showingReevaluation.value) return { kind: 'reevaluation', id: store.reevaluationId!, layer: layerName.value }
  const carrier = d.band.value?.scenario_id
  return d.runId.value && carrier ? { kind: 'final', run: d.runId.value, carrier, layer: layerName.value } : null
})
const grid = usePlanGrid(gridSource)
// uncovered is drawn as a binary layer like covered (1 = uncovered outdoor cell); its legend names both states
const layerSpec = computed(() => d.presentation.data.value?.layers.find((l) => l.name === (layerName.value === 'uncovered' ? 'covered' : layerName.value)))
const scale = computed(() => (grid.data.value && d.presentation.data.value ? scaleFor(layerSpec.value, grid.data.value.meta, d.presentation.data.value) : null))
const noPath = computed(() => d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3')
const opacity = ref(0.8)
const raster = useRasterImage(computed(() => grid.data.value ?? null), scale, noPath, opacity)
const rasterLayer = computed(() =>
  raster.url.value && grid.data.value ? { url: raster.url.value, corners: grid.data.value.meta.corners_wgs84 as [number, number][], opacity: opacity.value } : null,
)
/** the legend's scale: a binary layer names its two states (covered / not covered, uncovered / covered) */
const legendScale = computed<Scale | null>(() => {
  const s = scale.value
  if (!s || s.kind !== 'binary') return s
  const [off, on] = layerName.value === 'uncovered' ? ['uncoveredNo', 'uncoveredYes'] : ['coveredNo', 'coveredYes']
  return { ...s, kind: 'categorical', categories: [{ value: 1, label: t(`planning.layers.${on}`), color: s.lut[1]! }, { value: 0, label: t(`planning.layers.${off}`), color: s.lut[0]! }] }
})
const layerTitle = computed(() => (layerName.value ? t(`planning.layers.${layerName.value}`) : t('planning.noGrid')))

// ------------------------------------------------------------------ candidates and selected sites
// selected sites are drawn as numbered marks, so their own candidate ring is left out
const bandColor = computed(() => (d.band.value && d.colors.value[d.band.value.scenario_id]) || '#4146c8')
const candidates = computed(() => {
  if (!store.showCandidates) return []
  const selected = new Set(showingReevaluation.value ? store.reevaluationSites : d.sites.value.map((s) => s.id))
  return d.roofs.value.filter((r) => !selected.has(r.id)).map((r) => ({ id: r.id, lon: r.lon, lat: r.lat }))
})
const markers = computed<StationMarker[]>(() => {
  const color = bandColor.value
  // sector bearings are not drawn: plans before 2026-11-27 recorded scene yaw only (never reinterpreted)
  if (showingReevaluation.value) {
    // the sites of the re-evaluation shown on the map, in their order
    return store.reevaluationSites.flatMap((id, i) => {
      const r = d.roofs.value.find((x) => x.id === id)
      return r ? [{ id, label: `${i + 1} · ${id}`, lon: r.lon, lat: r.lat, enabled: true, sectors: [], color }] : []
    })
  }
  return d.sites.value.flatMap((s) => (s.roof ? [{ id: s.id, label: `${s.order} · ${s.id}`, lon: s.roof.lon, lat: s.roof.lat, enabled: true, sectors: [], color }] : []))
})

function onReady(m: MlMap): void {
  map.value = m
  // a view saved while in 3D keeps its tilt; the 2D map is shown flat
  if (!store.view3d && m.getPitch() > 0) m.jumpTo({ pitch: 0, bearing: 0 })
}

function focusSite(id: string): void {
  store.selectedSite = id
  const r = d.roofs.value.find((x) => x.id === id)
  if (r && map.value) map.value.easeTo({ center: [r.lon, r.lat], zoom: Math.max(map.value.getZoom(), 16.5), duration: 400 })
}

// ------------------------------------------------------------------ per-cell inspection (the profile's receiver point too)
function inspect(lon: number, lat: number): void {
  store.profilePoint = { lon, lat }
}
const cell = computed(() => {
  const p = store.profilePoint
  const g = grid.data.value
  if (!p || !g || !scale.value) return null
  const c = cellAt(g.meta, p.lon, p.lat)
  return c ? { ...c, reading: readCell(g.values[c.index], scale.value) } : null
})
const cellText = computed(() => {
  const r = cell.value?.reading
  if (!r) return null
  switch (r.kind) {
    case 'value':
      return `${r.text} ${r.unit}`.trim()
    case 'binary':
      return t(`planning.layers.${layerName.value === 'uncovered' ? (r.on ? 'uncoveredYes' : 'uncoveredNo') : r.on ? 'coveredYes' : 'coveredNo'}`)
    case 'category':
      return r.label
    default:
      return t(`planning.cell.${r.kind}`)
  }
})

// ------------------------------------------------------------------ sheets on the map, the free map between them
const G = 12
const STATUS = 40
const rtl = computed(() => ui.lang === 'ar')
const plansSheet = useSheetState('planning.plans', { size: 352, collapsed: false })
const toolsSheet = useSheetState('planning.tools', { size: 300, collapsed: false })
const legendOpen = ref(true)
const root = ref<HTMLElement | null>(null)
const box = reactive({ w: 1290, h: 690 })
let observer: ResizeObserver | null = null
onMounted(() => {
  if (!root.value || typeof ResizeObserver === 'undefined') return
  observer = new ResizeObserver(([e]) => {
    if (!e) return
    box.w = e.contentRect.width
    box.h = e.contentRect.height
  })
  observer.observe(root.value)
})
onBeforeUnmount(() => observer?.disconnect())

const plansMax = computed(() => Math.max(300, Math.min(520, Math.round(box.w * 0.42))))
const toolsMax = computed(() => Math.max(200, Math.min(640, box.h - 2 * G - STATUS - 140)))
const plansW = computed(() => Math.min(plansMax.value, Math.max(300, plansSheet.size)))
const toolsH = computed(() => Math.min(toolsMax.value, Math.max(180, toolsSheet.size)))
const start = computed(() => (plansSheet.collapsed ? G : G + plansW.value + G))
const bottom = computed(() => (toolsSheet.collapsed ? G + 40 + G : G + toolsH.value + G))
const insets = computed<MapInsets>(() => ({ top: G + STATUS, bottom: bottom.value, left: rtl.value ? 0 : start.value, right: rtl.value ? start.value : 0 }))
const px = (v: number) => `${v}px`
const plansStyle = computed(() => ({ insetBlockStart: px(G), insetInlineStart: px(G), insetBlockEnd: px(G), inlineSize: px(plansW.value) }))
const toolsStyle = computed(() =>
  toolsSheet.collapsed ? { insetBlockEnd: px(G), insetInlineStart: px(start.value) } : { insetBlockEnd: px(G), insetInlineStart: px(start.value), insetInlineEnd: px(G), blockSize: px(toolsH.value) },
)
// the map controls start below the top inset, so the top row may run to the end edge
const topStyle = computed(() => ({ insetBlockStart: px(G), insetInlineStart: px(start.value), insetInlineEnd: px(G) }))
const legendStyle = computed(() => ({ insetBlockEnd: px(bottom.value), insetInlineStart: px(start.value), maxBlockSize: `calc(100% - ${bottom.value + G + STATUS + G}px)` }))

const plansMeta = computed(() => {
  const b = d.band.value
  if (!b) return t('planning.plansN', { n: d.areaPlans.value.length })
  return `${ghz(b.frequency_hz)} GHz · ${t('planning.sitesN', { n: b.sites ?? 0 })} · ${pct(b.coverage_after.at(-1)) ?? '—'} %`
})
const TABS: DrawerTab[] = ['curve', 'history', 'frequency', 'reevaluate', 'genetic', 'profile']
const tabOptions = computed(() => TABS.map((tab) => ({ value: tab, label: t(`planning.drawer.short.${tab}`), title: t(`planning.drawer.${tab}`) })))

// ------------------------------------------------------------------ keyboard and palette (while shown)
const shown = useScreenActive()
function bandAt(n: number): void {
  const b = d.plan.value?.bands[n - 1]
  if (b) store.band = b.scenario_id
}
function centre(): void {
  const c = map.value?.getCenter()
  if (c) inspect(c.lng, c.lat)
}
const shortcuts: Shortcut[] = [
  ...[1, 2, 3, 4, 5].map((n) => ({ keys: `digit${n}`, run: () => bandAt(n) })),
  { keys: 'c', run: () => (store.showCandidates = !store.showCandidates) },
  { keys: 'p', run: () => (store.view3d = !store.view3d) },
  { keys: 'f', run: () => mapRef.value?.fitArea() },
  { keys: 'i', run: centre },
  { keys: '[', run: () => (plansSheet.collapsed = !plansSheet.collapsed) },
  { keys: 'b', run: () => (toolsSheet.collapsed = !toolsSheet.collapsed) },
]
const commands = () => [
  ...(d.plan.value?.bands ?? []).map((b, i) => ({ id: `plan-band-${b.scenario_id}`, label: `${t('planning.band')}: ${ghz(b.frequency_hz)} GHz`, hint: String(i + 1), icon: CircleDot, run: () => (store.band = b.scenario_id) })),
  { id: 'plan-candidates', label: t('planning.showCandidates'), hint: 'C', icon: CircleDot, run: () => (store.showCandidates = !store.showCandidates) },
  { id: 'plan-3d', label: t('planning.view.toggle'), hint: 'P', icon: Box, run: () => (store.view3d = !store.view3d) },
  ...TABS.map((tab) => ({ id: `plan-tool-${tab}`, label: `${t('planning.drawer.label')}: ${t(`planning.drawer.${tab}`)}`, icon: Wrench, run: () => openTool(tab) })),
  { id: 'plan-auto-studio', label: t('planning.run'), icon: Play, run: () => planInStudio('autoplan') },
  { id: 'plan-distribute-studio', label: t('planning.approximate'), icon: Sparkles, run: () => planInStudio('distribute') },
]
function openTool(tab: DrawerTab): void {
  store.drawerTab = tab
  toolsSheet.collapsed = false
}
useShortcuts(shortcuts)
provideCommands(commands)

const layerOptions = computed(() => [
  { value: 'none' as PlanLayer, title: t('planning.noGrid') },
  ...available.value.map((l) => ({ value: l, title: t(`planning.layers.${l}`) })),
])
const bandOptions = computed(() => (d.plan.value?.bands ?? []).map((b, i) => ({ value: b.scenario_id, title: `${ghz(b.frequency_hz)} GHz`, subtitle: `${b.label ?? b.scenario_id} · ${i + 1}`, ltr: true })))
const viewOptions = computed(() => [
  { value: false, label: t('planning.view.2dShort'), title: t('planning.view.2d') },
  { value: true, label: t('planning.view.3dShort'), title: t('planning.view.3d') },
])
const classificationResult = computed(() => (d.plan.value ? (d.classification.value.get(d.plan.value.run_id)?.result ?? d.plan.value.label) : null))
</script>

<template>
  <div ref="root" class="pl" data-testid="planning-screen">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="pl-tb">
        <button
          type="button"
          class="at-tool"
          :aria-pressed="store.showCandidates"
          :title="`${t('planning.showCandidates')} (C)`"
          data-testid="plan-candidates"
          @click="store.showCandidates = !store.showCandidates"
        >
          <CircleDot :size="16" aria-hidden="true" /><span>{{ t('planning.candidatesShort') }}</span>
        </button>
        <Segmented v-model="store.view3d" :options="viewOptions" :label="t('planning.view.toggle')" size="sm" testid="plan-view" />
        <span class="pl-tb__fill" />
        <!-- while the start sheet's empty state offers the same two actions, the toolbar leaves them out (one of each) -->
        <template v-if="!planActionsInPanel">
          <button type="button" class="at-tool" :title="t('planning.approximateHint')" aria-describedby="pl-hint-approx" data-testid="plan-approximate" @click="planInStudio('distribute')">
            <Sparkles :size="16" aria-hidden="true" /><span>{{ t('planning.approximate') }}</span>
          </button>
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" :title="t('planning.runHint')" aria-describedby="pl-hint-run" data-testid="plan-run" @click="planInStudio('autoplan')">
            <Play :size="15" aria-hidden="true" /><span>{{ t('planning.run') }}</span>
          </button>
          <span id="pl-hint-approx" class="tw:sr-only">{{ t('planning.approximateHint') }}</span>
          <span id="pl-hint-run" class="tw:sr-only">{{ t('planning.runHint') }}</span>
        </template>
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span v-if="cursor" class="pl-status">
        <span>{{ t('planning.cursor') }}</span>
        <bdi dir="ltr" class="num">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
      </span>
      <span v-if="d.plan.value" class="pl-status">{{ t('planning.candidates', { n: d.roofs.value.length }) }}</span>
      <span v-if="d.plan.value" class="pl-status pl-status--run">
        {{ t('planning.runLabel') }} <bdi dir="ltr" class="mono">{{ d.plan.value.run_id }}</bdi>
      </span>
    </Teleport>

    <StudioMap
      ref="mapRef"
      view-key="planning"
      :buildings="featureCollection"
      :receiver-box="d.area.value?.receiver_box ?? null"
      :clip-box="d.area.value?.clip_box ?? null"
      fill="plain"
      :view3d="store.view3d"
      :raster="rasterLayer"
      :stations="markers"
      :selected-station="store.selectedSite"
      :candidates="candidates"
      :cell-outline="cell?.outline ?? null"
      :insets="insets"
      :attribution="attributionFor(mapVariant)"
      @ready="onReady"
      @station="(id) => (store.selectedSite = id)"
      @cursor="(p) => (cursor = p)"
      @inspect="inspect"
    />

    <!-- the plans and their result per band: the start sheet -->
    <div v-if="!plansSheet.collapsed" class="pl__anchor pl__plans" :style="plansStyle">
      <Sheet
        :title="t('planning.plans')"
        :icon="Waypoints"
        :meta="plansMeta"
        :size="plansW"
        :collapsed="false"
        resize="inline-end"
        :min="300"
        :max="plansMax"
        class="pl__fill"
        testid="plan-sheet"
        @update:size="(v) => (plansSheet.size = v)"
        @update:collapsed="(v) => (plansSheet.collapsed = v)"
      >
        <template #meta><span class="pl__meta">{{ t('planning.plansN', { n: d.areaPlans.value.length }) }}</span></template>
        <PlanPanel @focus-site="focusSite" @studio="planInStudio" />
      </Sheet>
    </div>

    <!-- what the map shows, at the top of the free map (the folded plans sheet first) -->
    <div class="pl__anchor pl__top" :style="topStyle">
      <Sheet v-if="plansSheet.collapsed" :title="t('planning.plans')" :icon="Waypoints" :meta="plansMeta" :collapsed="true" testid="plan-sheet" @update:collapsed="(v) => (plansSheet.collapsed = v)" />
      <div v-if="d.plan.value" class="pl-chip">
        <ClassificationBadge :result="classificationResult" :label="d.plan.value.label" compact />
        <bdi dir="ltr" class="pl-chip__quiet">{{ d.plan.value.profile ?? '—' }} · {{ d.plan.value.backend }}</bdi>
      </div>
      <div v-if="d.plan.value" class="pl-chip" :class="{ 'pl-chip--note': showingReevaluation }" data-testid="plan-map-source">
        {{ showingReevaluation ? t('planning.reeval.mapNote') : t('planning.mapNote') }}
      </div>
      <div v-if="grid.isFetching.value && layerName" class="pl-chip pl-chip--quiet" role="status">
        <span class="pl-spin at-spin" aria-hidden="true" />{{ t('planning.gridLoading') }}
      </div>
      <div v-else-if="grid.error.value" class="pl-chip pl-chip--bad" role="alert">{{ t('planning.gridError') }}</div>
    </div>

    <!-- the legend: what the map shows and the view's choices (band, planning grid) -->
    <div class="pl__anchor pl__legend" :style="legendStyle">
      <RampLegend
        v-model:open="legendOpen"
        :scale="layerName ? legendScale : null"
        :title="layerTitle"
        :no-path="noPath"
        :clamped="raster.clamped.value.low + raster.clamped.value.high > 0"
        :testid="layerName === 'uncovered' ? 'uncovered-legend' : 'plan-legend'"
      >
        <template #controls>
          <div v-if="d.plan.value" class="pl-legend__controls">
            <ToolbarSelect v-model="store.band" :options="bandOptions" :label="t('planning.band')" max-width="100%" />
            <ToolbarSelect v-model="store.layer" :options="layerOptions" :label="t('planning.layer')" max-width="100%" />
          </div>
        </template>
        <ul v-if="d.plan.value" class="pl-legend__marks">
          <li><span class="pl-mark pl-mark--cand" aria-hidden="true" />{{ t('planning.legend.candidate') }}</li>
          <li><span class="pl-mark pl-mark--site" :style="{ '--c': bandColor }" aria-hidden="true" />{{ t('planning.legend.selected') }}</li>
        </ul>
        <p v-if="store.profilePoint" class="pl-legend__cell" data-testid="plan-cell">
          <span class="pl-legend__cell-label">{{ t('planning.cell.title') }}</span>
          <template v-if="layerName && cellText">
            <bdi v-if="cell?.reading.kind === 'value'" dir="ltr" class="num">{{ cellText }}</bdi>
            <span v-else>{{ cellText }}</span>
          </template>
          <span v-else class="pl-legend__cell-quiet">{{ layerName ? t('planning.cell.outside') : t('planning.cell.noLayer') }}</span>
        </p>
      </RampLegend>
    </div>

    <!-- the planning tools: the bottom sheet -->
    <div class="pl__anchor pl__tools" :style="toolsStyle">
      <Sheet
        :title="t('planning.drawer.label')"
        :icon="Wrench"
        :meta="t(`planning.drawer.${store.drawerTab}`)"
        :size="toolsH"
        :collapsed="toolsSheet.collapsed"
        resize="block-start"
        :min="180"
        :max="toolsMax"
        :class="{ pl__fill: !toolsSheet.collapsed }"
        testid="plan-tools"
        @update:size="(v) => (toolsSheet.size = v)"
        @update:collapsed="(v) => (toolsSheet.collapsed = v)"
      >
        <template #meta><span class="pl__meta" /></template>
        <template #actions>
          <Segmented v-model="store.drawerTab" :options="tabOptions" :label="t('planning.drawer.label')" size="sm" testid="plan-tabs" class="pl-tabs" />
        </template>
        <PlanDrawer @focus-site="focusSite" />
      </Sheet>
    </div>
  </div>
</template>

<style scoped>
.pl {
  position: relative;
  block-size: 100%;
  overflow: hidden;
  background: rgb(var(--v-theme-map-background));
}
.pl__anchor {
  position: absolute;
  z-index: 4;
}
.pl__fill {
  block-size: 100%;
}
.pl__plans {
  z-index: 5;
}
.pl__tools {
  z-index: 5;
}
.pl__top {
  z-index: 3;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  pointer-events: none;
}
.pl__top > * {
  pointer-events: auto;
}
.pl__legend {
  z-index: 3;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  overflow: auto;
}
.pl__meta {
  overflow: hidden;
  text-overflow: ellipsis;
}
.pl-tb {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.pl-tb__fill {
  flex: 1;
}
.pl-status {
  display: inline-flex;
  gap: 6px;
  white-space: nowrap;
}
.pl-status--run {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pl-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-inline-size: 100%;
  min-block-size: 32px;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 0.75rem;
  line-height: 1.35;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.pl-chip__quiet,
.pl-chip--quiet {
  color: rgb(var(--v-theme-ink-3));
}
.pl-chip--note {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
  box-shadow: var(--bns-elev-1), inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.pl-chip--bad {
  color: rgb(var(--v-theme-error));
  box-shadow: var(--bns-elev-1), inset 0 0 0 1px rgba(var(--v-theme-error), 0.5);
}
.pl-spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-ink-3), 0.35);
  border-block-start-color: rgb(var(--v-theme-ink-2));
}
.pl-legend__controls {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
}
.pl-legend__marks {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.pl-legend__marks li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.pl-mark {
  flex: none;
  inline-size: 11px;
  block-size: 11px;
  border-radius: 50%;
}
.pl-mark--cand {
  background: rgb(var(--v-theme-map-halo));
  box-shadow: inset 0 0 0 1.6px rgb(var(--v-theme-ink));
}
.pl-mark--site {
  background: var(--c);
  box-shadow: 0 0 0 2px rgb(var(--v-theme-map-halo)), 0 0 0 3px rgba(var(--v-theme-ink), 0.25);
}
.pl-legend__cell {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 8px;
  padding-block-start: 8px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.pl-legend__cell-label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.pl-legend__cell-quiet {
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
.pl-tabs {
  max-inline-size: min(640px, 62vw);
  overflow-x: auto;
}
</style>
