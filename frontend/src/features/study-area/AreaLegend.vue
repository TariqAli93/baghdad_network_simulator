<script setup lang="ts">
/** Map legend of the Study Area: building colour (height source or height) and the area outlines. */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { categoryLabel } from '@/features/projects/util'
import { CATEGORY_ORDER } from '@/features/study-area/report'

const props = defineProps<{
  fill: 'category' | 'height'
  categoryColors: Record<string, string>
  counts: Record<string, number> | undefined
  lut: string[]
  range: [number, number]
}>()
const { t, te } = useI18n()

const categories = computed(() => {
  const present = Object.keys(props.counts ?? {})
  return [...CATEGORY_ORDER, ...present.filter((c) => !(CATEGORY_ORDER as readonly string[]).includes(c))].filter((c) => (props.counts?.[c] ?? 0) > 0)
})
const gradient = computed(() => {
  const lut = props.lut
  if (!lut.length) return 'transparent'
  const stops = Array.from({ length: 7 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 6)]} ${(i / 6) * 100}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})
const ticks = computed(() => Array.from({ length: 4 }, (_, i) => Math.round(props.range[0] + ((props.range[1] - props.range[0]) * i) / 3)))
const label = (c: string) => categoryLabel(c, t, te)
</script>

<template>
  <div class="legend tw:pointer-events-auto tw:w-56 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-2.5 tw:text-2xs" role="group" :aria-label="fill === 'category' ? t('studyArea.legend.category') : t('studyArea.legend.height')">
    <div class="tw:mb-1.5 tw:flex tw:items-baseline tw:justify-between tw:gap-2">
      <span class="tw:font-semibold tw:text-ink">{{ fill === 'category' ? t('studyArea.legend.category') : t('studyArea.legend.height') }}</span>
      <bdi v-if="fill === 'height'" dir="ltr" class="tw:text-ink-3">m</bdi>
    </div>
    <ul v-if="fill === 'category'" class="tw:list-none tw:grid tw:gap-1 tw:ps-0">
      <li v-for="c in categories" :key="c" class="tw:flex tw:items-center tw:gap-1.5 tw:text-ink-2">
        <span class="sw" :style="{ background: categoryColors[c] ?? 'transparent' }" />
        <span class="tw:flex-1">{{ label(c) }}</span>
        <span class="num tw:text-ink-3">{{ (counts?.[c] ?? 0).toLocaleString('en') }}</span>
      </li>
    </ul>
    <div v-else dir="ltr">
      <div class="bar" :style="{ background: gradient }" />
      <div class="tw:mt-1 tw:flex tw:justify-between tw:text-ink-2">
        <span v-for="(tick, i) in ticks" :key="i" class="num">{{ tick }}{{ i === ticks.length - 1 ? '+' : '' }}</span>
      </div>
    </div>
    <p v-if="fill === 'height'" class="tw:mt-1 tw:text-ink-3">{{ t('studyArea.legend.clamped', { max: range[1] }) }}</p>
    <div class="tw:mt-2 tw:grid tw:gap-1 tw:border-t tw:border-line tw:pt-1.5 tw:text-ink-3">
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="line line--receiver" />{{ t('studyArea.legend.receiver') }}</span>
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="line line--clip" />{{ t('studyArea.legend.clip') }}</span>
    </div>
  </div>
</template>

<style scoped>
.sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 2px;
  flex: none;
  border: 1px solid rgb(var(--v-theme-border-strong));
}
.bar {
  block-size: 9px;
  border-radius: 2px;
  border: 1px solid rgb(var(--v-theme-border));
}
.line {
  inline-size: 18px;
  flex: none;
  border-block-start: 1.5px dashed rgb(var(--v-theme-map-area));
}
.line--clip {
  opacity: 0.45;
  border-block-start-width: 1px;
}
</style>
