<script setup lang="ts">
/**
 * The result layer's legend as a scale rail docked under the map (issue 6): never over the result it explains. It
 * names the layer and its unit, shows the colour range with five ticks (the backend's ramp and range, unchanged), the
 * "no path" colour and the transparent indoor cells, and says when values are clamped or the range is the run's own.
 * On a narrow map the texts of the keys give way to their swatches (the names stay as tooltips). Categorical layers
 * (serving station) list their categories along the rail.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Scale } from '@/features/map/raster'

const props = defineProps<{ scale: Scale; layer: string; noPath: string; clamped: boolean; runRange?: boolean; narrow?: boolean; approximate?: boolean }>()
const { t } = useI18n()

const gradient = computed(() => {
  const lut = props.scale.lut
  const stops = Array.from({ length: 11 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 10)]} ${i * 10}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})
function fmt(v: number): string {
  const a = Math.abs(v)
  return (a >= 10 || Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)).replace('-', '−')
}
const ticks = computed(() => Array.from({ length: 5 }, (_, i) => fmt((props.scale.vmin + ((props.scale.vmax - props.scale.vmin) * i) / 4) * props.scale.scale)))
const name = computed(() => t(`studio.layers.${props.layer}`))
</script>

<template>
  <div class="lg" :class="{ 'lg--narrow': narrow, 'lg--approx': approximate }" role="group" :aria-label="`${t('protoA.legend.title')}: ${name}`" data-testid="legend">
    <span class="legend lg__name">{{ name }}</span>
    <bdi v-if="scale.unit" dir="ltr" class="lg__unit">{{ scale.unit }}</bdi>
    <div v-if="scale.kind === 'seq'" dir="ltr" class="lg__scale">
      <div class="lg__bar" :style="{ background: gradient }" />
      <div class="lg__ticks"><span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span></div>
    </div>
    <ul v-else class="lg__cats">
      <template v-if="scale.kind === 'binary'">
        <li><span class="lg__sw" :style="{ background: scale.lut[1] }" />{{ t('common.yes') }}</li>
        <li><span class="lg__sw" :style="{ background: scale.lut[0] }" />{{ t('common.no') }}</li>
      </template>
      <li v-for="c in scale.categories" v-else :key="c.value"><span class="lg__sw" :style="{ background: c.color }" /><bdi dir="ltr" class="id">{{ c.label }}</bdi></li>
    </ul>
    <span class="lg__sep" aria-hidden="true" />
    <span class="lg__key" :title="t('studio.results.legendNoPath')"><span class="lg__sw" :style="{ background: noPath }" /><span class="lg__keyt">{{ t('studio.results.legendNoPath') }}</span></span>
    <span class="lg__key" :title="t('studio.results.legendIndoor')"><span class="lg__sw lg__sw--clear" /><span class="lg__keyt">{{ t('studio.results.legendIndoor') }}</span></span>
    <span v-if="runRange && scale.kind === 'seq'" class="lg__note lg__note--warn">{{ t('studio.results.legendRunRange') }}</span>
    <span v-else-if="clamped && scale.kind === 'seq'" class="lg__note">{{ t('studio.results.legendClamped') }}</span>
  </div>
</template>

<style scoped>
.lg {
  display: flex;
  align-items: center;
  gap: 10px;
  min-inline-size: 0;
  overflow: hidden;
  white-space: nowrap;
}
.lg__name {
  color: rgb(var(--v-theme-ink));
}
.lg--approx .lg__name {
  color: rgb(var(--v-theme-warning));
}
.lg__unit {
  margin-inline-start: -6px;
  font-family: var(--ia-mono);
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-3));
}
.lg__scale {
  flex: none;
  inline-size: 300px;
}
.lg--narrow .lg__scale {
  inline-size: 200px;
}
.lg__bar {
  block-size: 8px;
  border-radius: 1px;
  box-shadow: inset 0 0 0 1px color-mix(in srgb, rgb(var(--v-theme-ink)) 12%, transparent);
}
.lg__ticks {
  display: flex;
  justify-content: space-between;
  margin-block-start: 1px;
  font-family: var(--ia-mono);
  font-size: 10px;
  line-height: 12px;
  color: rgb(var(--v-theme-ink-2));
}
.lg__cats {
  display: flex;
  gap: 4px 12px;
  min-inline-size: 0;
  overflow: hidden;
  font-size: var(--ia-fs-caption);
}
.lg__cats li,
.lg__key {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-2));
}
.lg__sep {
  inline-size: 1px;
  block-size: 16px;
  flex: none;
  background: rgb(var(--v-theme-border));
}
.lg__sw {
  inline-size: 10px;
  block-size: 10px;
  flex: none;
  border-radius: 1px;
  box-shadow: inset 0 0 0 1px color-mix(in srgb, rgb(var(--v-theme-ink)) 20%, transparent);
}
.lg__sw--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.lg--narrow .lg__keyt {
  display: none;
}
.lg__note {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-3));
}
.lg__note--warn {
  color: rgb(var(--v-theme-warning));
}
</style>
