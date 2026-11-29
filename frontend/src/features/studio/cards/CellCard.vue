<script setup lang="ts">
/**
 * A grid cell picked on the map (a click on open ground, the context menu, or I at the map centre): every result
 * layer's value at that cell, read from the grids the backend recorded or evaluated (CellValue). Pinned to the end edge
 * like the station card; a stale result's values are dimmed and say so. Nothing is computed here.
 */
import { Grid3x3, X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { GridMeta } from '@/api/generated/model'
import CellValue from '@/features/studio/CellValue.vue'
import { useStudioData, type GridSource } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'
import { ghz, mhz } from '@/lib/format'

const props = defineProps<{ cell: { index: number; row: number; col: number } | null; grid: { meta: GridMeta } | null; source: GridSource; layers: string[]; stale: boolean }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const rows = computed(() => {
  const specs = d.presentation.data.value?.layers ?? []
  return props.layers.map((name) => {
    const spec = specs.find((l) => l.name === name || (name === 'serving_station' && l.name === 'serving_site'))
    return { name, unit: spec?.unit ?? '', scale: spec?.display_scale ?? 1 }
  })
})
const carrier = computed(() => d.carriers.value.find((c) => c.id === studio.carrier) ?? null)
const where = computed(() => (studio.inspectAt ? `${studio.inspectAt.lat.toFixed(5)}°N ${studio.inspectAt.lon.toFixed(5)}°E` : ''))
</script>

<template>
  <article class="cc" :aria-label="t('studio.inspect.cell')" data-testid="cell-card">
    <header class="cc__head">
      <Grid3x3 :size="17" aria-hidden="true" class="cc__icon" />
      <h2 class="cc__title">{{ t('studio.inspect.cell') }}</h2>
      <bdi v-if="cell" dir="ltr" class="cc__rc">[{{ cell.row }}, {{ cell.col }}]</bdi>
      <span class="cc__grow" />
      <button type="button" class="at-icon at-icon--sm" :aria-label="t('common.close')" :title="`${t('common.close')} (Esc)`" data-testid="cell-close" @click="emit('close')"><X :size="16" /></button>
    </header>
    <div class="cc__body">
      <p class="at-note"><bdi dir="ltr" class="num">{{ where }}</bdi></p>
      <p v-if="stale" class="at-note at-note--warn" role="status">{{ t('studio.results.stale') }}</p>
      <p v-if="!cell" class="at-note">{{ t('studio.inspect.outside') }}</p>
      <dl v-else class="at-rows" :class="{ 'cc--stale': stale }" data-testid="cell-values">
        <div v-for="l in rows" :key="l.name">
          <dt>{{ t(`studio.layers.${l.name}`) }}</dt>
          <dd><CellValue :source="source" :carrier="studio.carrier!" :layer="l.name" :index="cell.index" :unit="l.unit" :scale="l.scale" /></dd>
        </div>
      </dl>
      <p v-if="grid && carrier" class="at-note num"><bdi dir="ltr">{{ grid.meta.cell_size_m }} m · {{ ghz(carrier.frequency_hz) }} GHz · {{ mhz(carrier.bandwidth_hz) }} MHz</bdi></p>
    </div>
  </article>
</template>

<style scoped>
.cc {
  display: flex;
  flex-direction: column;
  max-block-size: 100%;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
  overflow: hidden;
}
.cc__head {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
}
.cc__icon {
  color: rgb(var(--v-theme-ink-2));
}
.cc__title {
  font-size: 1rem;
  font-weight: 600;
}
.cc__rc {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.cc__grow {
  flex: 1;
}
.cc__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-block-size: 0;
  padding: 4px 16px 16px;
  overflow: auto;
}
.cc--stale {
  opacity: 0.6;
}
</style>
