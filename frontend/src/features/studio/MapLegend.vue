<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Scale } from '@/features/map/raster'

const props = defineProps<{ scale: Scale; layer: string; noPath: string; clamped: boolean; runRange?: boolean }>()
const { t } = useI18n()

const gradient = computed(() => {
  const lut = props.scale.lut
  const stops = Array.from({ length: 9 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 8)]} ${(i / 8) * 100}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})
const ticks = computed(() => {
  const s = props.scale
  return Array.from({ length: 5 }, (_, i) => {
    const v = (s.vmin + ((s.vmax - s.vmin) * i) / 4) * s.scale
    return Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(1)
  })
})
</script>

<template>
  <div class="legend tw:pointer-events-auto tw:w-64 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-2.5 tw:text-2xs" role="group" :aria-label="t(`studio.layers.${layer}`)">
    <div class="tw:mb-1.5 tw:flex tw:items-baseline tw:justify-between tw:gap-2">
      <span class="tw:font-semibold tw:text-ink">{{ t(`studio.layers.${layer}`) }}</span>
      <bdi v-if="scale.unit" dir="ltr" class="tw:text-ink-3">{{ scale.unit }}</bdi>
    </div>
    <template v-if="scale.kind === 'seq'">
      <div dir="ltr">
        <div class="legend__bar" :style="{ background: gradient }" />
        <div class="tw:mt-1 tw:flex tw:justify-between tw:text-ink-2">
          <span v-for="(tick, i) in ticks" :key="i" class="num">{{ tick.replace('-', '−') }}</span>
        </div>
      </div>
    </template>
    <ul v-else class="tw:grid tw:grid-cols-2 tw:gap-x-3 tw:gap-y-1">
      <template v-if="scale.kind === 'binary'">
        <li class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw" :style="{ background: scale.lut[1] }" />{{ t('common.yes') }}</li>
        <li class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw" :style="{ background: scale.lut[0] }" />{{ t('common.no') }}</li>
      </template>
      <li v-for="c in scale.categories" v-else :key="c.value" class="tw:flex tw:items-center tw:gap-1.5">
        <span class="legend__sw" :style="{ background: c.color }" /><bdi dir="ltr" class="mono">{{ c.label }}</bdi>
      </li>
    </ul>
    <div class="tw:mt-2 tw:flex tw:flex-wrap tw:gap-x-3 tw:gap-y-1 tw:text-ink-3">
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw" :style="{ background: noPath }" />{{ t('studio.results.legendNoPath') }}</span>
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw legend__sw--clear" />{{ t('studio.results.legendIndoor') }}</span>
    </div>
    <p v-if="runRange && scale.kind === 'seq'" class="tw:mt-1.5 tw:text-warn">{{ t('studio.results.legendRunRange') }}</p>
    <p v-else-if="clamped && scale.kind === 'seq'" class="tw:mt-1.5 tw:text-ink-3">{{ t('studio.results.legendClamped') }}</p>
  </div>
</template>

<style scoped>
.legend__bar {
  block-size: 9px;
  border-radius: 2px;
  border: 1px solid rgb(var(--v-theme-border));
}
.legend__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 2px;
  flex: none;
  border: 1px solid rgb(var(--v-theme-border));
}
.legend__sw--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-border-strong)) 2px 3px);
}
</style>
