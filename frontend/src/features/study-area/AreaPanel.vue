<script setup lang="ts">
/**
 * The Study Area's stage sheet (start edge of the map): which area and height variant the map shows, then four stages
 * as tabs — the data-quality report and the dataset statistics; drawing (pointer or keyboard) and the new-area form;
 * the area's data (snapshot, scene builds, variants); observations and the worklist. It folds into a pill naming the
 * area and resizes along its map edge; size and fold state are the screen's panel state (projects' New project opens
 * it).
 */
import { MapPinned } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import Sheet from '@/components/Sheet.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { useActiveProject } from '@/features/projects/scope'
import { roleLabel } from '@/features/projects/util'
import AreaLifecycle from '@/features/study-area/AreaLifecycle.vue'
import AreaStatistics from '@/features/study-area/AreaStatistics.vue'
import type { AreaProposal } from '@/features/study-area/api'
import CreateAreaPanel from '@/features/study-area/CreateAreaPanel.vue'
import DatasetPanel from '@/features/study-area/DatasetPanel.vue'
import DrawList from '@/features/study-area/DrawList.vue'
import KeyboardDraw from '@/features/study-area/KeyboardDraw.vue'
import ObservationsPanel from '@/features/study-area/ObservationsPanel.vue'
import QualityReport from '@/features/study-area/QualityReport.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import { STAGE_SHEET, useStudyAreaStore } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

const emit = defineEmits<{
  focusBuilding: [id: string]
  selectShape: [id: string]
  removeShape: [id: string]
  clearShapes: []
  preview: [p: AreaProposal | null]
  kbdPlace: []
  kbdFinish: []
}>()
const { t, te } = useI18n()
const ui = useUiStore()
const store = useStudyAreaStore()
const d = useStudyAreaData()
const { project } = useActiveProject()
const panel = computed(() => ui.panel('study-area', 'left'))

const role = (r: string) => roleLabel(r, t, te)
const areaOptions = computed(() => (d.areas.data.value ?? []).map((a) => ({ value: a.name, title: (project.data.value?.study_areas.find((x) => x.name === a.name) as { display_name?: string } | undefined)?.display_name || a.name, subtitle: role(a.role), ltr: true })))
const variantOptions = computed(() => (d.area.value?.variants ?? []).map((v) => ({ value: v, title: v, subtitle: v === d.area.value?.primary_variant ? t('studyArea.defaultVariant') : undefined, ltr: true })))
/** the selected drawn outline, when the backend could measure it (the new-area form's source) */
const outline = computed(() => {
  const s = store.shapes.find((x) => x.id === store.selectedShape) ?? (store.shapes.length === 1 ? store.shapes[0] : undefined)
  return s?.input ?? null
})

type Tab = typeof store.tab
const TABS: Tab[] = ['data', 'draw', 'dataset', 'observations']
const tablist = ref<HTMLElement | null>(null)
function onTabKey(e: KeyboardEvent): void {
  const rtl = getComputedStyle(e.currentTarget as HTMLElement).direction === 'rtl'
  const i = TABS.indexOf(store.tab)
  let next: number | null = null
  if (e.key === 'ArrowRight') next = rtl ? i - 1 : i + 1
  else if (e.key === 'ArrowLeft') next = rtl ? i + 1 : i - 1
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = TABS.length - 1
  if (next === null) return
  e.preventDefault()
  store.tab = TABS[(next + TABS.length) % TABS.length]!
  requestAnimationFrame(() => tablist.value?.querySelector<HTMLElement>('[aria-selected="true"]')?.focus())
}

function setArea(name: string): void {
  ui.activeArea = name
  store.selectedBuilding = null
}
function setVariant(v: string): void {
  if (d.area.value && ui.projectId) ui.sceneVersions[JSON.stringify([ui.projectId, d.area.value.name])] = v
  store.selectedBuilding = null
}
function created(name: string): void {
  setArea(name)
  store.tab = 'dataset'
}
</script>

<template>
  <Sheet
    :title="t('nav.studyArea')"
    :icon="MapPinned"
    :meta="d.area.value?.name ?? null"
    resize="inline-end"
    :size="panel.size"
    :collapsed="panel.collapsed"
    :min="STAGE_SHEET.min"
    :max="STAGE_SHEET.max"
    testid="area-sheet"
    @update:size="(v) => (panel.size = v)"
    @update:collapsed="(v) => (panel.collapsed = v)"
  >
    <!-- the area is named by its select below; the folded pill names it (meta) -->
    <template #meta><span /></template>
    <template #toolbar>
      <div class="ap__pick">
        <span class="ap__label">{{ t('studyArea.area') }}</span>
        <ToolbarSelect :model-value="d.area.value?.name ?? null" :options="areaOptions" :label="t('studyArea.area')" mono compact max-width="100%" @update:model-value="(v) => v && setArea(v)" />
        <span class="ap__label">{{ t('studyArea.variant') }}</span>
        <ToolbarSelect :model-value="d.variant.value" :options="variantOptions" :label="t('studyArea.variant')" mono compact max-width="100%" placeholder="—" @update:model-value="setVariant" />
      </div>
      <AreaLifecycle v-if="ui.projectId" />
      <p v-if="d.area.value && !d.area.value.research_dataset" class="at-note at-note--warn ap__note">{{ t('projects.developmentData') }}</p>
      <p v-if="d.area.value?.created_in_studio" class="at-note ap__note">{{ t('studyArea.createdInStudio', { when: d.area.value.created_in_studio.slice(0, 10) }) }}</p>
      <div ref="tablist" class="ap__tabs" role="tablist" :aria-label="t('nav.studyArea')" @keydown="onTabKey">
        <button
          v-for="tab in TABS"
          :id="`area-tab-${tab}`"
          :key="tab"
          type="button"
          role="tab"
          class="ap__tab"
          :aria-selected="store.tab === tab"
          :aria-controls="`area-panel-${tab}`"
          :tabindex="store.tab === tab ? 0 : -1"
          :data-testid="`tab-${tab}`"
          @click="store.tab = tab"
        >
          <span class="ap__tabtext">{{ t(`studyArea.tabs.${tab}`) }}</span>
          <span v-if="tab === 'draw' && store.shapes.length" class="ap__badge num">{{ store.shapes.length }}</span>
        </button>
      </div>
    </template>

    <div :id="`area-panel-${store.tab}`" role="tabpanel" :aria-labelledby="`area-tab-${store.tab}`" class="ap__panel">
      <template v-if="store.tab === 'data'">
        <QualityReport @focus-building="(id) => emit('focusBuilding', id)" />
        <AreaStatistics @focus-building="(id) => emit('focusBuilding', id)" />
      </template>
      <template v-else-if="store.tab === 'draw'">
        <DrawList :shapes="store.shapes" :selected="store.selectedShape" @select="(id) => emit('selectShape', id)" @remove="(id) => emit('removeShape', id)" @clear="emit('clearShapes')" />
        <KeyboardDraw @place="emit('kbdPlace')" @finish="emit('kbdFinish')" />
        <div class="ap__rule" />
        <CreateAreaPanel :outline="outline" @preview="(p) => emit('preview', p)" @created="created" />
      </template>
      <DatasetPanel v-else-if="store.tab === 'dataset'" :key="d.areaName.value" />
      <ObservationsPanel v-else @focus-building="(id) => emit('focusBuilding', id)" />
    </div>
  </Sheet>
</template>

<style scoped>
.ap__pick {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 4px 10px;
}
.ap__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.ap__note {
  margin-block-start: 6px;
}
.ap__tabs {
  display: flex;
  gap: 2px;
  margin-block-start: 10px;
  padding: 3px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.ap__tab {
  display: inline-flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-inline-size: 0;
  block-size: 28px;
  padding-inline: 6px;
  border-radius: 7px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.ap__tab:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.ap__tab[aria-selected='true'] {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: 0 0 0 1px rgba(var(--v-theme-border-strong), 0.6), 0 1px 2px rgb(0 0 0 / 0.08);
}
.ap__tab:focus-visible {
  outline-offset: 1px;
}
.ap__tabtext {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ap__badge {
  display: inline-grid;
  place-items: center;
  min-inline-size: 18px;
  block-size: 18px;
  padding-inline: 4px;
  border-radius: 999px;
  font-size: 0.6875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
}
.ap__panel:focus-visible {
  outline-offset: -2px;
}
.ap__rule {
  block-size: 1px;
  background: rgb(var(--v-theme-border));
}
</style>
