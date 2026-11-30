<script setup lang="ts">
/**
 * Atlas's map legend (issue 6), presentation only: the layer's name and unit, its colour scale with ticks (the
 * backend's ramp from /presentation, unchanged; never mirrored), the "no path" colour and transparent indoor cells,
 * and the notes that change how it reads (values clamped, this run's own range, an approximate preview that is not
 * ray-traced, a stale result). It folds into a pill naming the layer with the ramp in small. The screen places it at
 * the free map's corner, never over a sheet; the `controls` slot holds what the screen lets the user choose there
 * (the layer, the carrier), the default slot display options.
 */
import { ChevronsDownUp, Layers } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Scale } from '@/features/map/raster'

const props = withDefaults(
  defineProps<{ scale: Scale | null; title: string; noPath: string; clamped?: boolean; runRange?: boolean; approximate?: boolean; stale?: boolean; collapsible?: boolean; testid?: string }>(),
  { clamped: false, runRange: false, approximate: false, stale: false, collapsible: true, testid: 'map-legend' },
)
const open = defineModel<boolean>('open', { default: true })
const { t } = useI18n()

const gradient = computed(() => {
  const lut = props.scale?.lut ?? []
  if (!lut.length) return 'none'
  const stops = Array.from({ length: 9 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 8)]} ${(i / 8) * 100}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})
const ticks = computed(() => {
  const s = props.scale
  if (!s) return []
  return Array.from({ length: 5 }, (_, i) => {
    const v = (s.vmin + ((s.vmax - s.vmin) * i) / 4) * s.scale
    return (Math.abs(v) >= 10 ? v.toFixed(0) : v.toFixed(1)).replace('-', '−')
  })
})
const unit = computed(() => props.scale?.unit ?? '')
</script>

<template>
  <button v-if="!open && collapsible" type="button" class="lg-pill" :title="t('shell.sheet.reopen', { name: t('shell.legend.title') })" :data-testid="`${testid}-pill`" @click="open = true">
    <Layers :size="16" aria-hidden="true" />
    <span class="lg-pill__title">{{ title }}</span>
    <bdi v-if="unit" dir="ltr" class="lg__unit">{{ unit }}</bdi>
    <span v-if="scale?.kind === 'seq'" class="lg-pill__ramp" :style="{ background: gradient }" aria-hidden="true" />
    <span v-if="approximate" class="lg-pill__approx" :data-testid="`${testid}-pill-approx`">{{ t('shell.legend.approximateShort') }}</span>
  </button>
  <section v-else class="lg" :aria-label="`${t('shell.legend.title')}: ${title}`" :data-testid="testid">
    <header class="lg__head">
      <slot name="title">
        <span class="lg__title">{{ title }}</span>
        <bdi v-if="unit" dir="ltr" class="lg__unit">{{ unit }}</bdi>
      </slot>
      <span class="lg__fill" />
      <button
        v-if="collapsible"
        type="button"
        class="at-icon at-icon--sm"
        :aria-label="t('shell.sheet.collapse', { name: t('shell.legend.title') })"
        :title="t('shell.sheet.collapse', { name: t('shell.legend.title') })"
        :data-testid="`${testid}-collapse`"
        @click="open = false"
      >
        <ChevronsDownUp :size="16" />
      </button>
    </header>
    <slot name="controls" />
    <div v-if="scale" class="lg__scale" :class="{ 'lg__scale--stale': stale }">
      <div v-if="scale.kind === 'seq'" dir="ltr">
        <div class="lg__bar" :style="{ background: gradient }" />
        <div class="lg__ticks"><span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span></div>
      </div>
      <ul v-else class="lg__cats">
        <template v-if="scale.kind === 'binary'">
          <li><span class="lg__sq" :style="{ background: scale.lut[1] }" />{{ t('common.yes') }}</li>
          <li><span class="lg__sq" :style="{ background: scale.lut[0] }" />{{ t('common.no') }}</li>
        </template>
        <li v-for="c in scale.categories" v-else :key="c.value"><span class="lg__sq" :style="{ background: c.color }" /><bdi dir="ltr">{{ c.label }}</bdi></li>
      </ul>
      <div class="lg__nodata">
        <span><span class="lg__sq" :style="{ background: noPath }" />{{ t('studio.results.legendNoPath') }}</span>
        <span><span class="lg__sq lg__sq--clear" />{{ t('studio.results.legendIndoor') }}</span>
      </div>
      <p v-if="approximate" class="lg__note lg__note--approx">{{ t('shell.legend.approximate') }}</p>
      <p v-if="runRange && scale.kind === 'seq'" class="lg__note lg__note--warn">{{ t('studio.results.legendRunRange') }}</p>
      <p v-else-if="clamped && scale.kind === 'seq'" class="lg__note">{{ t('studio.results.legendClamped') }}</p>
      <p v-if="stale" class="lg__note lg__note--warn">{{ t('shell.legend.stale') }}</p>
    </div>
    <p v-else class="lg__note">{{ t('shell.legend.noLayer') }}</p>
    <slot />
  </section>
</template>

<style scoped>
.lg {
  display: grid;
  gap: 10px;
  inline-size: 292px;
  max-inline-size: 100%;
  padding: 10px 12px 12px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  pointer-events: auto;
}
.lg__head {
  display: flex;
  align-items: center;
  gap: 6px;
  min-block-size: 28px;
  margin-block: -2px;
}
.lg__title {
  overflow: hidden;
  font-size: 0.9375rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.lg__unit {
  flex: none;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.lg__fill {
  flex: 1;
}
.lg__scale {
  display: grid;
  gap: 8px;
}
.lg__scale--stale .lg__bar {
  opacity: 0.55;
}
.lg__bar {
  block-size: 12px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.12);
}
.lg__ticks {
  display: flex;
  justify-content: space-between;
  margin-block-start: 4px;
  font-size: 0.75rem;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.lg__cats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 12px;
  font-size: 0.8125rem;
}
.lg__cats li,
.lg__nodata > span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.lg__nodata {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.lg__sq {
  flex: none;
  inline-size: 11px;
  block-size: 11px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.18);
}
.lg__sq--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.lg__note {
  font-size: 0.75rem;
  line-height: 1.4;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
.lg__note--warn {
  color: rgb(var(--v-theme-warning));
}
.lg__note--approx {
  padding: 6px 8px;
  border-radius: 8px;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.lg-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  block-size: 40px;
  padding-inline: 12px 14px;
  border-radius: 999px;
  font-size: 0.875rem;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  pointer-events: auto;
}
.lg-pill__title {
  font-weight: 600;
}
.lg-pill__approx {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.lg-pill__ramp {
  inline-size: 56px;
  block-size: 8px;
  border-radius: 2px;
}
</style>
