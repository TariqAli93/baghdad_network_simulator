<script setup lang="ts">
/** One recorded value of a run's grid at a cell (read from the Float32 grid; nothing computed here). */
import { computed, toRef } from 'vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import { useGrid } from '@/features/studio/data'

const props = defineProps<{ runId: string; carrier: string; layer: string; index: number; unit: string; scale: number }>()
const { t } = useI18n()
const grid = useGrid(toRef(props, 'runId'), toRef(props, 'carrier'), toRef(props, 'layer'))

const value = computed(() => grid.data.value?.values[props.index])
const label = computed(() => {
  const labels = grid.data.value?.meta.index_labels
  if (!labels || value.value === undefined || Number.isNaN(value.value)) return null
  return value.value < 0 ? t('studio.inspect.notServed') : labels[value.value] ?? String(value.value)
})
</script>

<template>
  <span v-if="grid.isPending.value" class="tw:text-ink-3">…</span>
  <span v-else-if="value === undefined || Number.isNaN(value)" class="tw:text-ink-3">{{ t('studio.inspect.indoor') }}</span>
  <bdi v-else-if="label" dir="ltr" class="mono">{{ label }}</bdi>
  <span v-else-if="value === -Infinity" class="tw:text-ink-3">{{ t('studio.inspect.noPath') }}</span>
  <span v-else-if="layer === 'covered'">{{ value > 0.5 ? t('common.yes') : t('common.no') }}</span>
  <bdi v-else-if="layer.startsWith('serving')" dir="ltr" class="num">{{ value.toFixed(0) }}</bdi>
  <Qty v-else :value="value * scale" :digits="Math.abs(value * scale) >= 100 ? 0 : 1" :unit="unit" />
</template>
