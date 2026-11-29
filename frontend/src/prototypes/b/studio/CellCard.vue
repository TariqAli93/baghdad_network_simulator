<script setup lang="ts">
/**
 * A grid cell picked on the map (Inspect: a click, the context menu, or I at the map centre): every result layer's
 * value at that cell, read from the grids the backend recorded or evaluated (production CellValue). Pinned to the
 * end edge like the station card; nothing is computed here.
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
</script>

<template>
  <article class="cc" :aria-label="t('studio.inspect.cell')" data-testid="b-cell-card">
    <header class="cc__head">
      <Grid3x3 :size="17" aria-hidden="true" class="cc__icon" />
      <h2 class="cc__title">{{ t('studio.inspect.cell') }}</h2>
      <bdi v-if="cell" dir="ltr" class="cc__rc">[{{ cell.row }}, {{ cell.col }}]</bdi>
      <span class="tw:flex-1" />
      <button type="button" class="b-icon" :aria-label="t('common.close')" @click="emit('close')"><X :size="16" /></button>
    </header>
    <div class="cc__body">
      <p v-if="stale" class="b-note b-note--warn">{{ t('studio.results.stale') }}</p>
      <p v-if="!cell" class="b-note">{{ t('studio.inspect.outside') }}</p>
      <dl v-else class="b-rows" :class="{ 'cc--stale': stale }">
        <div v-for="l in rows" :key="l.name">
          <dt>{{ t(`studio.layers.${l.name}`) }}</dt>
          <dd><CellValue :source="source" :carrier="studio.carrier!" :layer="l.name" :index="cell.index" :unit="l.unit" :scale="l.scale" /></dd>
        </div>
      </dl>
      <p v-if="grid && carrier" class="b-note b-num"><bdi dir="ltr">{{ grid.meta.cell_size_m }} m · {{ ghz(carrier.frequency_hz) }} GHz · {{ mhz(carrier.bandwidth_hz) }} MHz</bdi></p>
    </div>
  </article>
</template>

<style scoped>
.cc {
  display: flex;
  flex-direction: column;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--b-elev-2);
  overflow: hidden;
}
.cc__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block: 8px;
  padding-inline: 16px 8px;
}
.cc__icon {
  color: rgb(var(--v-theme-ink-2));
}
.cc__title {
  font-size: 16px;
  font-weight: 600;
}
.cc__rc {
  font-size: 12px;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.cc__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  padding: 4px 16px 16px;
  overflow: auto;
}
.cc--stale {
  opacity: 0.6;
}
</style>
