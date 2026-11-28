<script setup lang="ts">
import {
  Box,
  Copy,
  Crosshair,
  MousePointer2,
  Move,
  Play,
  Redo2,
  RotateCcw,
  Ruler,
  Square,
  TowerControl,
  Undo2,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getListJobsQueryKey, useCreateJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts } from '@/composables/shortcuts'
import { scaleFor, useRasterImage } from '@/features/map/raster'
import StudioMap, { type MapTool, type StationMarker } from '@/features/map/StudioMap.vue'
import InspectorPanel from '@/features/studio/InspectorPanel.vue'
import MapLegend from '@/features/studio/MapLegend.vue'
import NetworkPanel from '@/features/studio/NetworkPanel.vue'
import ResultsDrawer from '@/features/studio/ResultsDrawer.vue'
import { cellAt, useGrid, useStudioData } from '@/features/studio/data'
import { usePlacement } from '@/features/studio/placement'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'
import { useQueryClient } from '@tanstack/vue-query'

const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const queryClient = useQueryClient()
const active = useScreenActive()

const cursor = ref<{ lon: number; lat: number } | null>(null)
const mapRef = ref<InstanceType<typeof StudioMap> | null>(null)
const ctx = ref<{ lon: number; lat: number; x: number; y: number } | null>(null)

function copyCoordinates(): void {
  if (!ctx.value) return
  void navigator.clipboard?.writeText(`${ctx.value.lat.toFixed(6)}, ${ctx.value.lon.toFixed(6)}`)
  ctx.value = null
}
const measured = ref<number | null>(null)
const runDialog = ref(false)
const snack = ref<{ text: string; error?: boolean } | null>(null)

// ------------------------------------------------------------------ result layer of the shown carrier
const layers = computed(() => d.runCarrier.value?.layers ?? [])
const layerName = computed(() => (layers.value.includes(studio.layer) ? studio.layer : null))
const grid = useGrid(d.runId, computed(() => studio.carrier), layerName)
const layerSpec = computed(() => d.presentation.data.value?.layers.find((l) => l.name === layerName.value || (layerName.value === 'serving_station' && l.name === 'serving_site')))
const scale = computed(() => (grid.data.value && d.presentation.data.value ? scaleFor(layerSpec.value, grid.data.value.meta, d.presentation.data.value, studio.rangeMode) : null))
const raster = useRasterImage(
  computed(() => grid.data.value ?? null),
  scale,
  computed(() => d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3'),
  computed(() => studio.rasterOpacity),
)
const rasterLayer = computed(() =>
  raster.url.value && grid.data.value ? { url: raster.url.value, corners: grid.data.value.meta.corners_wgs84 as [number, number][], opacity: studio.rasterOpacity } : null,
)

// ------------------------------------------------------------------ stations on the map
const scenarioColor = computed(() => {
  const colors = (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>
  const c = d.carriers.value.find((x) => x.id === studio.carrier)
  return colors[c?.preset ?? c?.id ?? ''] ?? colors[studio.carrier ?? ''] ?? '#4146c8'
})
const markers = computed<StationMarker[]>(() => {
  const siteColors = d.presentation.data.value?.site_colors ?? ['#2a6f97']
  return studio.stations.map((s, i) => {
    const own = s.carriers.find((c) => c.carrier_id === studio.carrier)
    const on = s.enabled && !!own?.enabled
    const v = s.carriers_mode === 'explicit' ? own : { ...s.values, enabled: true }
    // bearings of the (possibly edited) working copy: sector 1 bearing + k·360°/n, as the station record defines them
    const sectors = on && v && v.pattern !== 'iso' ? Array.from({ length: v.sectors }, (_, k) => ({ bearingDeg: (v.azimuth_deg + (360 * k) / v.sectors) % 360, color: scenarioColor.value })) : []
    return { id: s.station_id, label: s.station_id, lon: s.lon, lat: s.lat, enabled: on, hypothetical: s.mount !== 'rooftop', sectors: studio.showSectors ? sectors : [], color: siteColors[i % siteColors.length]! }
  })
})

// ------------------------------------------------------------------ inspection
const cell = computed(() => (grid.data.value && studio.inspectAt ? cellAt(grid.data.value.meta, studio.inspectAt.lon, studio.inspectAt.lat) : null))

function onInspect(lon: number, lat: number): void {
  studio.inspectAt = { lon, lat }
  studio.selected = null
}

function onBuilding(id: string | null): void {
  studio.selectedBuilding = id
}

// placing and moving go through the core (roof snapping, the template's values, the core's refusals)
const placement = usePlacement()
watch(raster.error, (e) => e && (snack.value = { text: `${t('studio.results.rasterFailed')} (${e})`, error: true }))
watch(placement.message, (m) => {
  if (m) snack.value = { text: m, error: true }
  placement.message.value = null
})

async function onAdd(lon: number, lat: number): Promise<void> {
  if (await placement.add(lon, lat, d.selectedCarriers.value.map((c) => c.id))) studio.tool = 'select'
}

async function onMoved(id: string, lon: number, lat: number): Promise<void> {
  // a refused move leaves the station where it was: put its marker back
  if (!(await placement.move(id, lon, lat))) mapRef.value?.syncMarkers()
}

/** keyboard alternatives to pointer-only map actions: act at the map centre (crosshair shown while focused) */
function centre(): { lon: number; lat: number } | null {
  const c = mapRef.value?.map?.getCenter()
  return c ? { lon: c.lng, lat: c.lat } : null
}

// ------------------------------------------------------------------ run
const createJob = useCreateJob()
function startRun(): void {
  const carriers = d.selectedCarriers.value.map((c) => c.id)
  if (!studio.experimentId || !carriers.length) return
  const before = new Set((queryClient.getQueryData<Job[]>(getListJobsQueryKey({ limit: 20 })) ?? []).map((j) => j.job_id))
  createJob.mutate(
    { data: { experiment_id: studio.experimentId, carriers, kind: 'workspace_run' } },
    {
      // the job is queued (202); its progress and the new run arrive through the server's events
      onSuccess: (job) => {
        runDialog.value = false
        const known = before.has(job.job_id) // the same configuration is already queued or running
        snack.value = { text: known ? t('studio.run.already') : job.state === 'queued' ? t('studio.run.queued') : t('studio.run.started') }
        void queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
      },
      onError: (e) => {
        runDialog.value = false
        snack.value = { text: e instanceof ApiError ? e.message : String((e as Error).message), error: true }
      },
    },
  )
}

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
  { keys: 'shift+a', run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { keys: 'i', run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { keys: 'escape', run: () => ((studio.tool = 'select'), (studio.inspectAt = null)) },
  { keys: 'delete, backspace', when: () => !!studio.selected, run: () => studio.remove(studio.selected!) },
  { keys: 'ctrl+z', run: () => studio.undo() },
  { keys: 'ctrl+y, ctrl+shift+z', run: () => studio.redo() },
  { keys: 'ctrl+enter', run: () => (runDialog.value = true) },
  { keys: 'ctrl+s', inInputs: true, run: () => (snack.value = { text: t('studio.editedNote') }) },
  { keys: '[', run: () => ui.togglePanel('studio', 'left') },
  { keys: ']', run: () => ui.togglePanel('studio', 'right') },
  { keys: 'b', run: () => ui.togglePanel('studio', 'bottom') },
  ...[1, 2, 3, 4, 5].map((n) => ({ keys: `digit${n}`, run: () => { const c = d.selectedCarriers.value[n - 1]; if (c) studio.carrier = c.id } })),
])
provideCommands(() => [
  ...tools.map((tool) => ({ id: `tool-${tool.id}`, label: t(`studio.tools.${tool.id}`), hint: tool.key, icon: tool.icon, run: () => (studio.tool = tool.id) })),
  { id: 'view3d', label: t('studio.view.toggle'), hint: 'P', icon: Box, run: () => (studio.view3d = !studio.view3d) },
  { id: 'add-centre', label: t('studio.keyboard.addCentre'), hint: 'Shift+A', icon: TowerControl, run: () => { const c = centre(); if (c) void onAdd(c.lon, c.lat) } },
  { id: 'inspect-centre', label: t('studio.keyboard.inspectCentre'), hint: 'I', icon: Crosshair, run: () => { const c = centre(); if (c) onInspect(c.lon, c.lat) } },
  { id: 'run', label: t('studio.run.title'), hint: 'Ctrl+Enter', icon: Play, run: () => (runDialog.value = true) },
  ...d.selectedCarriers.value.map((c, i) => ({ id: `carrier-${c.id}`, label: `${t('studio.carrier')}: ${(c.frequency_hz / 1e9).toFixed(2)} GHz`, hint: String(i + 1), icon: Crosshair, run: () => (studio.carrier = c.id) })),
])

const hint = computed(() => (studio.tool === 'add' || studio.tool === 'move' || studio.tool === 'measure' ? t(`studio.hint.${studio.tool}`) : null))
const ghz = (hz: number) => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
const attribution = computed(() => (d.variant.value.includes('3d_globfp') ? '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)' : '© OpenStreetMap contributors (ODbL)'))
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <ToolbarSelect
          v-model="studio.experimentId"
          :options="d.areaExperiments.value.map((e) => ({ value: e.experiment_id, title: e.name, subtitle: `${e.enabled_stations} · ${e.profile} · ${e.runs}` }))"
          :label="t('studio.experiment')"
          :placeholder="t('studio.noExperiment')"
          max-width="15rem"
          compact
        />
        <v-tooltip v-if="studio.edited" :text="t('studio.editedNote')" max-width="360">
          <template #activator="{ props }">
            <v-chip v-bind="props" color="warning" size="small" class="tw:shrink-0">{{ t('studio.edited') }}</v-chip>
          </template>
        </v-tooltip>
        <div class="tw:flex tw:shrink-0 tw:items-center">
          <v-btn icon size="small" variant="text" :disabled="!studio.past.length" :aria-label="t('studio.undo')" :title="`${t('studio.undo')} (Ctrl+Z)`" @click="studio.undo()"><Undo2 :size="16" /></v-btn>
          <v-btn icon size="small" variant="text" :disabled="!studio.future.length" :aria-label="t('studio.redo')" :title="`${t('studio.redo')} (Ctrl+Y)`" @click="studio.redo()"><Redo2 :size="16" /></v-btn>
          <v-btn v-if="studio.edited" icon size="small" variant="text" :aria-label="t('studio.revert')" :title="t('studio.revert')" @click="studio.revert()"><RotateCcw :size="15" /></v-btn>
        </div>
        <v-divider vertical class="tw:my-2" />
        <v-btn-toggle v-model="studio.tool" mandatory :aria-label="t('studio.tools.label')" class="tw:shrink-0">
          <v-btn v-for="tool in tools" :key="tool.id" :value="tool.id" :title="`${t(`studio.tools.${tool.id}`)} (${tool.key})`" :aria-label="t(`studio.tools.${tool.id}`)" min-width="32" height="28">
            <component :is="tool.icon" :size="15" />
          </v-btn>
        </v-btn-toggle>
        <v-divider vertical class="tw:my-2" />
        <div class="tw:flex tw:min-w-0 tw:items-center tw:gap-1 tw:overflow-x-auto" role="radiogroup" :aria-label="t('studio.carrier')">
          <button
            v-for="(c, i) in d.selectedCarriers.value"
            :key="c.id"
            type="button"
            role="radio"
            :aria-checked="studio.carrier === c.id"
            class="band tw:flex tw:h-7 tw:shrink-0 tw:items-center tw:gap-1 tw:rounded-control tw:px-1.5 tw:text-xs"
            :class="{ 'band--on': studio.carrier === c.id }"
            :style="{ '--band': (d.presentation.data.value?.scenario_colors as Record<string, string> | undefined)?.[c.preset ?? c.id] ?? '#888' }"
            :title="`${c.label ?? c.id} · ${i + 1}`"
            @click="studio.carrier = c.id"
          >
            <span class="band__swatch" aria-hidden="true" />
            <bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }}</bdi>
          </button>
          <span class="tw:shrink-0 tw:text-2xs tw:text-ink-3">GHz</span>
        </div>
        <ToolbarSelect
          v-model="studio.layer"
          :options="layers.map((l) => ({ title: t(`studio.layers.${l}`), value: l }))"
          :label="t('studio.layer')"
          max-width="12rem"
          class="tw:min-w-24 tw:shrink-0"
          compact
        />
        <v-btn-toggle v-model="studio.view3d" mandatory class="tw:shrink-0" :aria-label="t('studio.view.toggle')">
          <v-btn :value="false" min-width="34" height="28" :title="`${t('studio.view.2d')} (P)`"><Square :size="14" /></v-btn>
          <v-btn :value="true" min-width="34" height="28" :title="`${t('studio.view.3d')} (P)`"><Box :size="14" /></v-btn>
        </v-btn-toggle>
        <div class="tw:flex-1" />
        <v-btn color="primary" :prepend-icon="Play" :disabled="!studio.experimentId || !d.selectedCarriers.value.length" class="tw:shrink-0" @click="runDialog = true">
          {{ t('studio.run.button') }}
        </v-btn>
      </div>
    </Teleport>

    <Teleport v-if="active" to="#status-slot" defer>
      <span v-if="cursor" class="tw:flex tw:gap-2">
        <span>{{ t('studio.cursor') }}</span>
        <bdi dir="ltr" class="num mono">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
      </span>
      <span v-if="measured !== null" class="tw:text-accent"><Qty :value="measured.toFixed(1)" unit="m" /></span>
      <span v-if="d.run.data.value" class="tw:truncate">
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
        :raster="rasterLayer"
        :stations="markers"
        :selected-station="studio.selected"
        :selected-building="studio.selectedBuilding"
        :beamwidth-deg="d.presentation.data.value?.antenna.half_power_beamwidth_deg ?? null"
        :tool="studio.tool"
        :attribution="attribution"
        :cell-outline="cell?.outline ?? null"
        @station="(id) => ((studio.selected = id), (studio.inspectAt = null), (studio.selectedBuilding = null))"
        @station-moved="onMoved"
        @add="onAdd"
        @inspect="onInspect"
        @building="onBuilding"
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

      <div class="overlay overlay--top tw:pointer-events-none tw:absolute tw:inset-x-3 tw:top-3 tw:flex tw:items-start tw:gap-2">
        <div v-if="d.run.data.value" class="tw:pointer-events-auto tw:flex tw:items-center tw:gap-2 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs">
          <ClassificationBadge :result="d.run.data.value.classification.result" :label="d.run.data.value.classification.label" />
          <span class="tw:text-ink-3">{{ d.run.data.value.profile?.name ?? '' }}</span>
        </div>
        <div v-if="studio.edited" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-stale/50 tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-stale">{{ t('studio.results.stale') }}</div>
        <div v-if="hint" class="tw:pointer-events-auto tw:ms-auto tw:me-12 tw:rounded-panel tw:bg-ink tw:px-2.5 tw:py-1 tw:text-2xs tw:text-surface">{{ hint }}</div>
      </div>
      <MapLegend v-if="scale && layerName" class="tw:absolute tw:bottom-3 tw:start-3" :scale="scale" :layer="layerName" :no-path="d.presentation.data.value?.colormaps.sequential_bad ?? '#e9e8e3'" :clamped="raster.clamped.value.low + raster.clamped.value.high > 0" :run-range="studio.rangeMode === 'run'" />

      <template #end><InspectorPanel :cell="cell" :grid="grid.data.value ?? null" /></template>
      <template #bottom><ResultsDrawer /></template>
    </WorkspaceLayout>

    <v-dialog v-model="runDialog" max-width="480">
      <v-card class="tw:border tw:border-line">
        <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.run.title') }}</div>
        <v-card-text class="tw:grid tw:gap-3 tw:text-sm">
          <p>{{ t('studio.run.confirm', { name: d.experiment.data.value?.config.name ?? '', carriers: d.selectedCarriers.value.map((c) => `${ghz(c.frequency_hz)} GHz`).join(', ') }) }}</p>
          <p v-if="studio.edited" class="tw:text-warn">{{ t('studio.run.needsSave') }}</p>
        </v-card-text>
        <v-card-actions class="tw:justify-end tw:gap-2 tw:px-4 tw:pb-3">
          <v-btn variant="text" @click="runDialog = false">{{ t('common.cancel') }}</v-btn>
          <v-btn color="primary" :loading="createJob.isPending.value" @click="startRun">{{ t('studio.run.start') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
    <v-snackbar :model-value="!!snack" :color="snack?.error ? 'error' : undefined" @update:model-value="snack = null">{{ snack?.text }}</v-snackbar>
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
</style>
