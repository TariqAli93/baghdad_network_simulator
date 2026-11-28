<script setup lang="ts">
/**
 * Colour legend of an Analysis map (shared scale of A and B, or the diverging scale of B − A). Values are shown
 * in display units (raw × scale); the bar is never mirrored in Arabic (it reads low → high left to right).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    title: string
    unit: string
    lut: string[]
    vmin: number
    vmax: number
    scale?: number
    noPath: string
    noPathLabel?: string
    note?: string | null
    signed?: boolean
    clamped?: boolean
    /** drawn in a strip (no frame) instead of floating over a map */
    flat?: boolean
  }>(),
  { scale: 1, noPathLabel: undefined, note: null, signed: false, clamped: false, flat: false },
)
const { t } = useI18n()

const gradient = computed(() => {
  const lut = props.lut
  if (!lut.length) return 'transparent'
  const stops = Array.from({ length: 9 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 8)]} ${(i / 8) * 100}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})

const ticks = computed(() =>
  Array.from({ length: 5 }, (_, i) => {
    const v = (props.vmin + ((props.vmax - props.vmin) * i) / 4) * props.scale
    if (Math.abs(v) < 1e-9) return '0'
    const s = Math.abs(v) >= 10 ? v.toFixed(0) : Math.abs(v) >= 1 ? v.toFixed(1) : v.toFixed(2)
    const signed = props.signed && v > 0 ? `+${s}` : s
    return signed.replace('-', '−')
  }),
)
</script>

<template>
  <div
    class="legend tw:pointer-events-auto tw:text-2xs"
    :class="flat ? 'tw:w-full tw:px-3 tw:py-2' : 'tw:w-56 tw:max-w-[calc(100%-1.5rem)] tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-2.5'"
    role="group"
    :aria-label="title"
  >
    <div class="tw:mb-1.5 tw:flex tw:items-baseline tw:justify-between tw:gap-2">
      <span class="tw:truncate tw:font-semibold tw:text-ink">{{ title }}</span>
      <bdi v-if="unit" dir="ltr" class="tw:shrink-0 tw:text-ink-3">{{ unit }}</bdi>
    </div>
    <div dir="ltr">
      <div class="legend__bar" :style="{ background: gradient }" />
      <div class="tw:mt-1 tw:flex tw:justify-between tw:text-ink-2">
        <span v-for="(tick, i) in ticks" :key="i" class="num">{{ tick }}</span>
      </div>
    </div>
    <div class="tw:mt-2 tw:flex tw:flex-wrap tw:gap-x-3 tw:gap-y-1 tw:text-ink-3">
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw" :style="{ background: noPath }" />{{ noPathLabel ?? t('analysis.legend.noPath') }}</span>
      <span class="tw:flex tw:items-center tw:gap-1.5"><span class="legend__sw legend__sw--clear" />{{ t('analysis.legend.indoor') }}</span>
    </div>
    <p v-if="note" class="tw:mt-1.5 tw:text-ink-3">{{ note }}</p>
    <p v-if="clamped" class="tw:mt-1 tw:text-ink-3">{{ t('analysis.legend.clamped') }}</p>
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
