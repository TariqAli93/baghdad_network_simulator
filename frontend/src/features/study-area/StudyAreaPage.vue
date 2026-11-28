<script setup lang="ts">
/**
 * Study Area (spec v2.1 §2, screen 2): the active area's buildings with their recorded heights (2D by height
 * source or height, 3D extruded), the data-quality report, each building's height provenance, and outline
 * drawing (polygon, rectangle, circle) measured by the backend. Prototype: drawn outlines are not saved;
 * fetching buildings and building the scene arrive in phase 3.
 */
import { Box, Circle, MousePointer2, Palette, Pentagon, RectangleHorizontal, Ruler, Square, Trash2 } from '@lucide/vue'
import type { Map as MlMap } from 'maplibre-gl'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useValidateGeometry } from '@/api/generated/geometry/geometry'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts, type Shortcut } from '@/composables/shortcuts'
import StudioMap from '@/features/map/StudioMap.vue'
import AreaLegend from '@/features/study-area/AreaLegend.vue'
import AreaPanel from '@/features/study-area/AreaPanel.vue'
import BuildingInspector from '@/features/study-area/BuildingInspector.vue'
import { attributionFor, useStudyAreaData } from '@/features/study-area/data'
import { createAreaDraw, type AreaDraw, type DrawColors } from '@/features/study-area/draw'
import { drawKind, geometryBounds, validationInput, type DrawnFeature } from '@/features/study-area/geometry'
import { useStudyAreaStore, type DrawTool } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const store = useStudyAreaStore()
const d = useStudyAreaData()
const theme = useTheme()

const HEIGHT_RANGE: [number, number] = [0, 45]
const cursor = ref<{ lon: number; lat: number } | null>(null)
const map = shallowRef<MlMap | null>(null)
let draw: AreaDraw | null = null

// ------------------------------------------------------------------ drawing and measurement
const validate = useValidateGeometry()

async function measure(id: string, feature: DrawnFeature): Promise<void> {
  const input = validationInput(feature)
  const shape = store.upsertShape(id, drawKind(feature), input)
  const rev = ++shape.rev
  shape.error = null
  if (!input) {
    shape.result = null
    shape.error = new Error(t('studyArea.draw.unsupported'))
    return
  }
  shape.pending = true
  try {
    const result = await validate.mutateAsync({ data: input })
    if (shape.rev === rev) shape.result = result
  } catch (e) {
    if (shape.rev === rev) shape.error = e
  } finally {
    if (shape.rev === rev) shape.pending = false
  }
}

function colors(): DrawColors {
  const c = theme.current.value.colors as Record<string, string>
  return { accent: c.primary ?? '#4146c8', ink: c.ink ?? '#161a21', surface: c.surface ?? '#ffffff' }
}

function onReady(m: MlMap): void {
  map.value = m
  // a view saved while in 3D keeps its tilt; the 2D map is shown flat
  if (!store.view3d && m.getPitch() > 0) m.jumpTo({ pitch: 0, bearing: 0 })
  draw = createAreaDraw(m, colors(), {
    finish: (id, feature, drawn) => {
      void measure(id, feature)
      if (!drawn) return
      store.tab = 'draw'
      // leave the drawing mode after Terra Draw has finished its own clean-up, then select the new outline
      setTimeout(() => {
        store.tool = 'select'
        draw?.setTool('select')
        draw?.select(id)
      })
    },
    select: (id) => (store.selectedShape = id),
    deselect: () => (store.selectedShape = null),
    deleted: (ids) => store.removeShapes(ids),
  })
  // outlines of an earlier visit are not restored (not saved in the prototype)
  store.removeShapes(store.shapes.map((s) => s.id))
  draw.setTool(store.tool)
}

watch(() => store.tool, (tool) => draw?.setTool(tool))
watch(() => theme.current.value.dark, () => draw?.restyle(colors()))
onBeforeUnmount(() => {
  draw?.dispose()
  draw = null
})

function setTool(tool: DrawTool): void {
  store.tool = tool
}
function removeShape(id: string): void {
  draw?.remove([id])
  store.removeShapes([id])
}
function removeSelected(): void {
  if (store.selectedShape) removeShape(store.selectedShape)
}
function clearShapes(): void {
  draw?.clear()
  store.removeShapes(store.shapes.map((s) => s.id))
}
function selectShape(id: string): void {
  store.tool = 'select'
  draw?.setTool('select')
  draw?.select(id)
  store.selectedShape = id
}

// ------------------------------------------------------------------ buildings
function focusBuilding(id: string): void {
  store.selectedBuilding = id
  const f = d.buildings.data.value?.features.find((x) => x.properties.id === id)
  const b = geometryBounds(f?.geometry as { type?: unknown; coordinates?: unknown } | undefined)
  if (b && map.value) map.value.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 160, maxZoom: 17.5, duration: 400, pitch: map.value.getPitch() })
}

// ------------------------------------------------------------------ keyboard and palette (while shown)
const shown = useScreenActive()
const tools: { id: DrawTool; key: string; icon: typeof MousePointer2 }[] = [
  { id: 'select', key: 'V', icon: MousePointer2 },
  { id: 'polygon', key: 'P', icon: Pentagon },
  { id: 'rectangle', key: 'R', icon: RectangleHorizontal },
  { id: 'circle', key: 'C', icon: Circle },
]
const shortcuts: Shortcut[] = [
  ...tools.map((tool) => ({ keys: tool.key.toLowerCase(), run: () => setTool(tool.id) })),
  { keys: 'delete, backspace', when: () => !!store.selectedShape, run: removeSelected },
  { keys: 'escape', run: () => setTool('select') },
  { keys: '[', run: () => ui.togglePanel('study-area', 'left') },
  { keys: ']', run: () => ui.togglePanel('study-area', 'right') },
]
const commands = () => [
  ...tools.map((tool) => ({ id: `area-tool-${tool.id}`, label: t(`studyArea.tools.${tool.id}`), hint: tool.key, icon: tool.icon, run: () => setTool(tool.id) })),
  { id: 'area-3d', label: t('studyArea.view.toggle'), icon: Box, run: () => (store.view3d = !store.view3d) },
  { id: 'area-fill', label: t('studyArea.fill.toggle'), icon: Palette, run: () => (store.fill = store.fill === 'category' ? 'height' : 'category') },
]
useShortcuts(shortcuts)
provideCommands(commands)

const variantOptions = computed(() => (d.area.value?.variants ?? []).map((v) => ({ value: v, title: v, subtitle: v === d.area.value?.primary_variant ? t('studyArea.defaultVariant') : undefined, ltr: true })))
const hint = computed(() => (store.tool === 'select' ? null : t(`studyArea.hint.${store.tool}`)))
const buildingCount = computed(() => d.buildings.data.value?.features.length ?? null)
/** buildings per display category: the quality report's counts, else the shown footprints' own categories */
const categoryCounts = computed<Record<string, number> | undefined>(() => {
  const q = d.quality.data.value?.display_category_counts
  if (q) return q
  const features = d.buildings.data.value?.features
  if (!features) return undefined
  const out: Record<string, number> = {}
  for (const f of features) out[f.properties.cat] = (out[f.properties.cat] ?? 0) + 1
  return out
})
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <ToolbarSelect
          :model-value="d.variant.value"
          :options="variantOptions"
          :label="t('studyArea.variant')"
          mono
          compact
          max-width="17rem"
          @update:model-value="(v) => d.area.value && (store.variantByArea[d.area.value.name] = v)"
        />
        <v-btn-toggle v-model="store.fill" mandatory class="tw:shrink-0" :aria-label="t('studyArea.fill.label')">
          <v-btn value="category" height="28" :title="t('studyArea.fill.category')">{{ t('studyArea.fill.categoryShort') }}</v-btn>
          <v-btn value="height" height="28" :title="t('studyArea.fill.height')">{{ t('studyArea.fill.heightShort') }}</v-btn>
        </v-btn-toggle>
        <v-btn-toggle v-model="store.view3d" mandatory class="tw:shrink-0" :aria-label="t('studyArea.view.toggle')">
          <v-btn :value="false" min-width="34" height="28" :title="t('studyArea.view.2d')" :aria-label="t('studyArea.view.2d')"><Square :size="14" /></v-btn>
          <v-btn :value="true" min-width="34" height="28" :title="t('studyArea.view.3d')" :aria-label="t('studyArea.view.3d')"><Box :size="14" /></v-btn>
        </v-btn-toggle>
        <v-divider vertical class="tw:my-2" />
        <v-btn-toggle :model-value="store.tool" mandatory class="tw:shrink-0" :aria-label="t('studyArea.tools.label')" @update:model-value="setTool">
          <v-btn v-for="tool in tools" :key="tool.id" :value="tool.id" min-width="32" height="28" :title="`${t(`studyArea.tools.${tool.id}`)} (${tool.key})`" :aria-label="t(`studyArea.tools.${tool.id}`)">
            <component :is="tool.icon" :size="15" />
          </v-btn>
        </v-btn-toggle>
        <v-btn icon size="small" variant="text" :disabled="!store.selectedShape" :aria-label="t('studyArea.tools.delete')" :title="`${t('studyArea.tools.delete')} (Delete)`" @click="removeSelected">
          <Trash2 :size="16" />
        </v-btn>
        <div class="tw:flex-1" />
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span v-if="cursor" class="tw:flex tw:gap-2">
        <span>{{ t('studyArea.cursor') }}</span>
        <bdi dir="ltr" class="num mono">{{ cursor.lat.toFixed(5) }}°N {{ cursor.lon.toFixed(5) }}°E</bdi>
      </span>
      <span v-if="buildingCount !== null">{{ t('studyArea.status.buildings', { n: buildingCount.toLocaleString('en') }) }}</span>
      <span v-if="store.shapes.length" class="tw:text-warn">{{ t('studyArea.status.notSaved') }}</span>
    </Teleport>

    <WorkspaceLayout screen="study-area" :bottom="false">
      <template #start>
        <AreaPanel @focus-building="focusBuilding" @select-shape="selectShape" @remove-shape="removeShape" @clear-shapes="clearShapes" />
      </template>

      <StudioMap
        view-key="study-area"
        :buildings="d.featureCollection.value"
        :receiver-box="d.area.value?.receiver_box ?? null"
        :clip-box="d.area.value?.clip_box ?? null"
        :fill="store.fill"
        :category-colors="(d.presentation.data.value?.height_category_colors as Record<string, string> | undefined) ?? {}"
        :height-lut="d.presentation.data.value?.colormaps.sequential ?? []"
        :height-range="HEIGHT_RANGE"
        :view3d="store.view3d"
        :selected-building="store.selectedBuilding"
        :tool="store.tool === 'select' ? 'select' : 'draw'"
        :attribution="attributionFor(d.variant.value)"
        @ready="onReady"
        @building="(id) => (store.selectedBuilding = id)"
        @cursor="(p) => (cursor = p)"
      />

      <div class="tw:pointer-events-none tw:absolute tw:inset-x-3 tw:top-3 tw:flex tw:items-start tw:gap-2">
        <div v-if="d.buildings.isLoading.value" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-ink-2" role="status">
          {{ t('studyArea.loadingBuildings') }}
        </div>
        <div v-else-if="d.buildings.error.value" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-bad/50 tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-bad" role="alert">
          {{ t('studyArea.buildingsError') }}
          <button type="button" class="tw:ms-1 tw:underline" @click="d.buildings.refetch()">{{ t('common.retry') }}</button>
        </div>
        <div v-if="store.view3d" class="tw:pointer-events-auto tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:px-2 tw:py-1 tw:text-2xs tw:text-ink-2">
          <Ruler :size="12" class="tw:me-1 tw:inline" aria-hidden="true" />{{ t('studyArea.view.note') }}
        </div>
        <div v-if="hint" class="tw:pointer-events-auto tw:ms-auto tw:me-12 tw:rounded-panel tw:bg-ink tw:px-2.5 tw:py-1 tw:text-2xs tw:text-surface">{{ hint }}</div>
      </div>
      <AreaLegend
        class="tw:absolute tw:bottom-3 tw:start-3"
        :fill="store.fill"
        :category-colors="(d.presentation.data.value?.height_category_colors as Record<string, string> | undefined) ?? {}"
        :counts="categoryCounts"
        :lut="d.presentation.data.value?.colormaps.sequential ?? []"
        :range="HEIGHT_RANGE"
      />

      <template #end><BuildingInspector @focus="focusBuilding" /></template>
    </WorkspaceLayout>
  </div>
</template>
