<script setup lang="ts">
/**
 * Network Planning (spec v2.1 §2, screen 4): recorded SINR-greedy site plans (scripts/plan_sites.py). The map
 * shows the plan's candidate roofs, the sites selected for the chosen band in selection order, and the run's own
 * planning grid (coverage, SINR, serving site). The toolbar opens the planning tools that edit an experiment's design
 * in the Simulation Studio (automatic planning, approximate placement: studioLink.ts). The site count reached is a
 * sufficient set found by a heuristic, never a minimum.
 */
import { Box, CircleDot, Play, Sparkles, Square } from '@lucide/vue'
import type { Map as MlMap } from 'maplibre-gl'
import { computed, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListBuildings } from '@/api/generated/study-areas/study-areas'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts, type Shortcut } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import StudioMap, { type StationMarker } from '@/features/map/StudioMap.vue'
import PlanDrawer from '@/features/planning/PlanDrawer.vue'
import PlanPanel from '@/features/planning/PlanPanel.vue'
import { usePlanGrid, usePlanningData, type PlanGridSource } from '@/features/planning/data'
import { usePlanningStore, type PlanLayer } from '@/features/planning/store'
import { usePlanInStudio } from '@/features/planning/studioLink'
import MapLegend from '@/features/studio/MapLegend.vue'
import { attributionFor, toFeatureCollection } from '@/features/study-area/data'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const store = usePlanningStore()
const d = usePlanningData()
const planInStudio = usePlanInStudio()

const cursor = ref<{ lon: number; lat: number } | null>(null)
const map = shallowRef<MlMap | null>(null)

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
// uncovered is drawn as a binary layer like covered (1 = uncovered outdoor cell); its legend says so
const layerSpec = computed(() => d.presentation.data.value?.layers.find((l) => l.name === (layerName.value === 'uncovered' ? 'covered' : layerName.value)))
const scale = computed(() => (grid.data.value && d.presentation.data.value ? scaleFor(layerSpec.value, grid.data.value.meta, d.presentation.data.value) : null))
const noPath = computed(() => d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3')
const opacity = ref(0.8)
const raster = useRasterImage(computed(() => grid.data.value ?? null), scale, noPath, opacity)
const rasterLayer = computed(() =>
  raster.url.value && grid.data.value ? { url: raster.url.value, corners: grid.data.value.meta.corners_wgs84 as [number, number][], opacity: opacity.value } : null,
)

// ------------------------------------------------------------------ candidates and selected sites
// selected sites are drawn as numbered markers, so their own candidate ring is left out
const candidates = computed(() => {
  if (!store.showCandidates) return []
  const selected = new Set(showingReevaluation.value ? store.reevaluationSites : d.sites.value.map((s) => s.id))
  return d.roofs.value.filter((r) => !selected.has(r.id)).map((r) => ({ id: r.id, lon: r.lon, lat: r.lat }))
})
const markers = computed<StationMarker[]>(() => {
  const color = (d.band.value && d.colors.value[d.band.value.scenario_id]) || '#4146c8'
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

// ------------------------------------------------------------------ keyboard and palette (while shown)
const shown = useScreenActive()
function bandAt(n: number): void {
  const b = d.plan.value?.bands[n - 1]
  if (b) store.band = b.scenario_id
}
const shortcuts: Shortcut[] = [
  ...[1, 2, 3, 4, 5].map((n) => ({ keys: `digit${n}`, run: () => bandAt(n) })),
  { keys: 'c', run: () => (store.showCandidates = !store.showCandidates) },
  { keys: '[', run: () => ui.togglePanel('planning', 'left') },
  { keys: 'b', run: () => ui.togglePanel('planning', 'bottom') },
]
const commands = () => [
  ...(d.plan.value?.bands ?? []).map((b, i) => ({ id: `plan-band-${b.scenario_id}`, label: `${t('planning.band')}: ${ghz(b.frequency_hz)} GHz`, hint: String(i + 1), icon: CircleDot, run: () => (store.band = b.scenario_id) })),
  { id: 'plan-candidates', label: t('planning.showCandidates'), hint: 'C', icon: CircleDot, run: () => (store.showCandidates = !store.showCandidates) },
  { id: 'plan-3d', label: t('planning.view.toggle'), icon: Box, run: () => (store.view3d = !store.view3d) },
  { id: 'plan-auto-studio', label: t('planning.run'), icon: Play, run: () => planInStudio('autoplan') },
  { id: 'plan-distribute-studio', label: t('planning.approximate'), icon: Sparkles, run: () => planInStudio('distribute') },
]
useShortcuts(shortcuts)
provideCommands(commands)

const layerOptions = computed(() => [
  { value: 'none' as PlanLayer, title: t('planning.noGrid') },
  ...available.value.map((l) => ({ value: l, title: t(`planning.layers.${l}`) })),
])
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <div class="tw:flex tw:min-w-0 tw:items-center tw:gap-1 tw:overflow-x-auto" role="radiogroup" :aria-label="t('planning.band')">
          <button
            v-for="(b, i) in d.plan.value?.bands ?? []"
            :key="b.scenario_id"
            type="button"
            role="radio"
            :aria-checked="d.band.value?.scenario_id === b.scenario_id"
            class="band tw:flex tw:h-7 tw:shrink-0 tw:items-center tw:gap-1.5 tw:rounded-control tw:px-2 tw:text-xs"
            :class="{ 'band--on': d.band.value?.scenario_id === b.scenario_id }"
            :style="{ '--band': d.colors.value[b.scenario_id] ?? '#888' }"
            :title="`${b.label ?? b.scenario_id} · ${i + 1}`"
            @click="store.band = b.scenario_id"
          >
            <span class="band__swatch" aria-hidden="true" />
            <Qty :value="ghz(b.frequency_hz)" unit="GHz" />
          </button>
        </div>
        <ToolbarSelect v-if="d.plan.value" v-model="store.layer" :options="layerOptions" :label="t('planning.layer')" max-width="13rem" compact />
        <v-btn
          v-if="d.plan.value"
          icon
          size="small"
          variant="text"
          :color="store.showCandidates ? 'primary' : undefined"
          :aria-pressed="store.showCandidates"
          :aria-label="t('planning.showCandidates')"
          :title="`${t('planning.showCandidates')} (C)`"
          @click="store.showCandidates = !store.showCandidates"
        >
          <CircleDot :size="16" />
        </v-btn>
        <v-btn-toggle v-model="store.view3d" mandatory class="tw:shrink-0" :aria-label="t('planning.view.toggle')">
          <v-btn :value="false" min-width="34" height="28" :title="t('planning.view.2d')" :aria-label="t('planning.view.2d')"><Square :size="14" /></v-btn>
          <v-btn :value="true" min-width="34" height="28" :title="t('planning.view.3d')" :aria-label="t('planning.view.3d')"><Box :size="14" /></v-btn>
        </v-btn-toggle>
        <div class="tw:flex-1" />
        <v-btn variant="text" :prepend-icon="Sparkles" class="tw:shrink-0" :title="t('planning.approximateHint')" data-testid="plan-approximate" @click="planInStudio('distribute')">{{ t('planning.approximate') }}</v-btn>
        <v-btn variant="outlined" :prepend-icon="Play" class="tw:shrink-0" :title="t('planning.runHint')" data-testid="plan-run" @click="planInStudio('autoplan')">{{ t('planning.run') }}</v-btn>
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span v-if="cursor" class="tw:flex tw:gap-2">
        <span>{{ t('planning.cursor') }}</span>
        <bdi dir="ltr" class="num mono">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
      </span>
      <span v-if="d.plan.value">{{ t('planning.candidates', { n: d.roofs.value.length }) }}</span>
      <span v-if="d.plan.value" class="tw:truncate">
        {{ t('planning.runLabel') }} <bdi dir="ltr" class="mono">{{ d.plan.value.run_id }}</bdi>
      </span>
    </Teleport>

    <WorkspaceLayout screen="planning" :sizes="{ left: 380 }" :end="false">
      <template #start><PlanPanel @focus-site="focusSite" /></template>

      <StudioMap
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
        :attribution="attributionFor(mapVariant)"
        @ready="onReady"
        @station="(id) => (store.selectedSite = id)"
        @cursor="(p) => (cursor = p)"
        @inspect="(lon, lat) => (store.profilePoint = { lon, lat })"
      />

      <div class="tw:pointer-events-none tw:absolute tw:inset-x-3 tw:top-3 tw:flex tw:flex-wrap tw:items-start tw:gap-2 tw:pe-12">
        <div v-if="d.plan.value" class="tw:pointer-events-auto tw:flex tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs">
          <ClassificationBadge :result="d.classification.value.get(d.plan.value.run_id)?.result ?? d.plan.value.label" :label="d.plan.value.label" />
          <bdi dir="ltr" class="mono tw:text-ink-3">{{ d.plan.value.profile ?? '' }} · {{ d.plan.value.backend }}</bdi>
        </div>
        <div v-if="d.plan.value" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-ink-2" data-testid="plan-map-source">
          {{ showingReevaluation ? t('planning.reeval.mapNote') : t('planning.mapNote') }}
        </div>
        <div v-if="grid.isFetching.value && layerName" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-ink-3" role="status">{{ t('common.loading') }}</div>
        <div v-else-if="grid.error.value" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-bad/50 tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-bad" role="alert">{{ t('planning.gridError') }}</div>
      </div>
      <div class="tw:pointer-events-none tw:absolute tw:bottom-3 tw:start-3 tw:grid tw:gap-2">
        <MapLegend v-if="scale && layerName && layerName !== 'uncovered'" :scale="scale" :layer="layerName" :no-path="noPath" :clamped="raster.clamped.value.low + raster.clamped.value.high > 0" />
        <div v-else-if="scale && layerName === 'uncovered'" class="tw:pointer-events-auto tw:grid tw:gap-1 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-2.5 tw:text-2xs" role="group" :aria-label="t('planning.layers.uncovered')" data-testid="uncovered-legend">
          <span class="tw:font-semibold tw:text-ink">{{ t('planning.layers.uncovered') }}</span>
          <span class="tw:flex tw:items-center tw:gap-1.5"><span class="unc" :style="{ background: scale.lut[1] }" />{{ t('planning.layers.uncoveredYes') }}</span>
          <span class="tw:flex tw:items-center tw:gap-1.5"><span class="unc" :style="{ background: scale.lut[0] }" />{{ t('planning.layers.uncoveredNo') }}</span>
        </div>
        <div v-if="d.plan.value" class="tw:pointer-events-auto tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2.5 tw:py-1.5 tw:text-2xs tw:text-ink-2">
          <span class="tw:flex tw:items-center tw:gap-1.5"><span class="cand" aria-hidden="true" />{{ t('planning.legend.candidate') }}</span>
          <span class="tw:flex tw:items-center tw:gap-1.5"><span class="sel" :style="{ '--c': (d.band.value && d.colors.value[d.band.value.scenario_id]) || '#4146c8' }" aria-hidden="true" />{{ t('planning.legend.selected') }}</span>
        </div>
      </div>

      <template #bottom><PlanDrawer @focus-site="focusSite" /></template>
    </WorkspaceLayout>
  </div>
</template>

<style scoped>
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
.unc {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 2px;
}
.cand {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 50%;
  border: 1.4px solid rgb(var(--v-theme-ink));
}
.sel {
  inline-size: 0;
  block-size: 0;
  border-inline: 5px solid transparent;
  border-block-end: 9px solid var(--c);
}
</style>
