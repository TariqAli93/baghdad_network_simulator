<script setup lang="ts">
/**
 * Colour legend of an A/B map, drawn as the strip under the map: the layer and unit, the backend's ramp with its ticks
 * in display units (raw × scale; never mirrored: it reads low → high left to right in Arabic too), the "no path" colour
 * and the transparent indoor cells, and the notes that change how it reads (one scale for A and B, the symmetric range
 * of B − A, values clamped to the end colours). `signed` ticks carry their sign (a difference).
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
  <div class="al" :class="{ 'al--float': !flat }" role="group" :aria-label="`${title}${unit ? ` (${unit})` : ''}`">
    <div class="al__head">
      <span class="al__title">{{ title }}</span>
      <bdi v-if="unit" dir="ltr" class="al__unit">{{ unit }}</bdi>
    </div>
    <div dir="ltr">
      <div class="al__bar" :style="{ background: gradient }" />
      <div class="al__ticks">
        <span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span>
      </div>
    </div>
    <div class="al__keys">
      <span><span class="al__sq" :style="{ background: noPath }" />{{ noPathLabel ?? t('analysis.legend.noPath') }}</span>
      <span><span class="al__sq al__sq--clear" />{{ t('analysis.legend.indoor') }}</span>
    </div>
    <p v-if="note" class="al__note">{{ note }}</p>
    <p v-if="clamped" class="al__note">{{ t('analysis.legend.clamped') }}</p>
  </div>
</template>

<style scoped>
.al {
  display: grid;
  gap: 6px;
  padding: 10px 14px;
  font-size: 0.75rem;
}
.al--float {
  inline-size: 292px;
  max-inline-size: calc(100% - 24px);
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.al__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.al__title {
  overflow: hidden;
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink));
}
.al__unit {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.al__bar {
  block-size: 10px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.12);
}
.al__ticks {
  display: flex;
  justify-content: space-between;
  margin-block-start: 3px;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.al__keys {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 14px;
  color: rgb(var(--v-theme-ink-2));
}
.al__keys > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.al__sq {
  flex: none;
  inline-size: 11px;
  block-size: 11px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.18);
}
.al__sq--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.al__note {
  line-height: 1.4;
  color: rgb(var(--v-theme-ink-3));
}
</style>
