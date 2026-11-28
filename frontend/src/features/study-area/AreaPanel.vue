<script setup lang="ts">
/** Start panel of the Study Area: area and variant, data quality, and the outlines drawn in this browser. */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { keyOf } from '@/features/projects/util'
import DrawList from '@/features/study-area/DrawList.vue'
import QualityReport from '@/features/study-area/QualityReport.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import { useStudyAreaStore } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

const emit = defineEmits<{ focusBuilding: [id: string]; selectShape: [id: string]; removeShape: [id: string]; clearShapes: [] }>()
const { t, te } = useI18n()
const ui = useUiStore()
const store = useStudyAreaStore()
const d = useStudyAreaData()

const role = (r: string) => (te(`projects.role.${keyOf(r)}`) ? t(`projects.role.${keyOf(r)}`) : r)
const areaOptions = computed(() => (d.areas.data.value ?? []).map((a) => ({ value: a.name, title: a.name, subtitle: role(a.role), ltr: true })))
const variantOptions = computed(() => (d.area.value?.variants ?? []).map((v) => ({ value: v, title: v, subtitle: v === d.area.value?.primary_variant ? t('studyArea.defaultVariant') : undefined, ltr: true })))

function setArea(name: string): void {
  ui.activeProject = name
  store.selectedBuilding = null
}
function setVariant(v: string): void {
  if (d.area.value) store.variantByArea[d.area.value.name] = v
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <v-tabs v-model="store.tab" class="tw:shrink-0 tw:border-b tw:border-line">
      <v-tab value="data">{{ t('studyArea.tabs.data') }}</v-tab>
      <v-tab value="draw">
        {{ t('studyArea.tabs.draw') }}
        <span v-if="store.shapes.length" class="num tw:ms-1.5 tw:rounded-sm tw:bg-surface-variant tw:px-1 tw:text-2xs tw:text-ink-2">{{ store.shapes.length }}</span>
      </v-tab>
    </v-tabs>

    <div v-if="store.tab === 'data'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <div class="tw:grid tw:gap-1.5 tw:border-b tw:border-line tw:px-3 tw:py-2.5">
        <div class="field">
          <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.area') }}</span>
          <ToolbarSelect :model-value="d.area.value?.name ?? null" :options="areaOptions" :label="t('studyArea.area')" mono compact max-width="100%" @update:model-value="(v) => v && setArea(v)" />
        </div>
        <div class="field">
          <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.variant') }}</span>
          <ToolbarSelect :model-value="d.variant.value" :options="variantOptions" :label="t('studyArea.variant')" mono compact max-width="100%" @update:model-value="setVariant" />
        </div>
        <p v-if="d.area.value && !d.area.value.research_dataset" class="tw:text-2xs tw:text-warn">{{ t('projects.developmentData') }}</p>
      </div>
      <QualityReport @focus-building="(id) => emit('focusBuilding', id)" />
    </div>

    <DrawList
      v-else
      class="tw:min-h-0 tw:flex-1"
      :shapes="store.shapes"
      :selected="store.selectedShape"
      @select="(id) => emit('selectShape', id)"
      @remove="(id) => emit('removeShape', id)"
      @clear="emit('clearShapes')"
    />
  </div>
</template>

<style scoped>
.field {
  display: grid;
  grid-template-columns: 6.5rem minmax(0, 1fr);
  align-items: center;
  gap: 8px;
}
</style>
