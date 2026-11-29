<script setup lang="ts">
/**
 * The legend is the map's view control (Atlas): which carrier and which result layer the map shows, the layer's
 * colour scale with its unit and range, the "no path" colour and transparent indoor cells, and when values are
 * clamped or the range is this run's own. It sits at the free map's bottom start corner, above the results sheet,
 * never over a sheet (issue 6); folded it is a pill naming the layer and carrier with the ramp in small. The ramp is
 * the backend's (/presentation), unchanged.
 */
import { ChevronDown, ChevronsDownUp, Layers } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Scale } from '@/features/map/raster'
import { useStudioData } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'
import { ghz } from '@/lib/format'

import Segmented from '../ui/Segmented.vue'
import Toggle from '../ui/Toggle.vue'

const props = defineProps<{ scale: Scale | null; layer: string | null; layers: string[]; noPath: string; clamped: boolean; runRange: boolean; approximate: boolean; stale: boolean }>()
const open = defineModel<boolean>('open', { default: true })
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const display = ref(false)

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const carriers = computed(() => studio.selectedCarriers.map((c) => ({ value: c.id, label: ghz(c.frequency_hz), swatch: colors.value[c.preset] ?? '#888', ltr: true, title: `${c.label ?? c.id} · ${ghz(c.frequency_hz)} GHz` })))
const shown = computed(() => studio.selectedCarriers.find((c) => c.id === studio.carrier) ?? null)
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
const layerTitle = computed(() => (props.layer ? t(`studio.layers.${props.layer}`) : t('studio.layers.none')))
const unit = computed(() => props.scale?.unit ?? '')
</script>

<template>
  <button v-if="!open" type="button" class="lg-pill" :title="t('protoB.sheet.reopen', { name: t('protoB.legend.title') })" data-testid="b-legend-pill" @click="open = true">
    <Layers :size="16" aria-hidden="true" />
    <span class="lg-pill__title">{{ layerTitle }}</span>
    <bdi v-if="unit" dir="ltr" class="lg-pill__unit">{{ unit }}</bdi>
    <span v-if="scale?.kind === 'seq'" class="lg-pill__ramp" :style="{ background: gradient }" aria-hidden="true" />
    <bdi v-if="shown" dir="ltr" class="lg-pill__carrier"><span class="lg__sw" :style="{ background: colors[shown.preset] ?? '#888' }" />{{ ghz(shown.frequency_hz) }} GHz</bdi>
  </button>
  <section v-else class="lg" :aria-label="t('protoB.legend.title')" data-testid="b-legend">
    <header class="lg__head">
      <v-menu location="top start" max-height="420">
        <template #activator="{ props: menu, isActive }">
          <button v-bind="menu" type="button" class="lg__layer" :class="{ 'lg__layer--open': isActive }" :disabled="!layers.length" :aria-label="t('studio.layer')" data-testid="b-layer">
            <span class="lg__layer-name">{{ layerTitle }}</span>
            <bdi v-if="unit" dir="ltr" class="lg__unit">{{ unit }}</bdi>
            <ChevronDown :size="14" class="lg__chev" aria-hidden="true" />
          </button>
        </template>
        <div class="b-pop">
          <p class="b-pop__head">{{ t('studio.layer') }}</p>
          <v-list density="compact" bg-color="transparent">
            <v-list-item v-for="l in layers" :key="l" :active="l === studio.layer" :data-layer="l" @click="studio.layer = l">
              <span class="tw:text-sm">{{ t(`studio.layers.${l}`) }}</span>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
      <span class="tw:flex-1" />
      <button type="button" class="b-icon" :aria-label="t('protoB.sheet.collapse', { name: t('protoB.legend.title') })" :title="t('protoB.sheet.collapse', { name: t('protoB.legend.title') })" data-testid="b-legend-collapse" @click="open = false"><ChevronsDownUp :size="16" /></button>
    </header>

    <Segmented v-if="carriers.length" :model-value="studio.carrier ?? ''" :options="carriers" :label="t('studio.carrier')" size="sm" class="lg__carriers" testid="b-carrier-switch" @update:model-value="(v) => (studio.carrier = v)" />

    <div v-if="scale" class="lg__scale" :class="{ 'lg__scale--stale': stale }">
      <template v-if="scale.kind === 'seq'">
        <div dir="ltr">
          <div class="lg__bar" :style="{ background: gradient }" />
          <div class="lg__ticks"><span v-for="(tick, i) in ticks" :key="i">{{ tick }}</span></div>
        </div>
      </template>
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
      <p v-if="approximate" class="lg__note lg__note--approx">{{ t('protoB.legend.approximate') }}</p>
      <p v-if="runRange && scale.kind === 'seq'" class="lg__note lg__note--warn">{{ t('studio.results.legendRunRange') }}</p>
      <p v-else-if="clamped && scale.kind === 'seq'" class="lg__note">{{ t('studio.results.legendClamped') }}</p>
      <p v-if="stale" class="lg__note lg__note--warn">{{ t('protoB.legend.stale') }}</p>
    </div>
    <p v-else class="lg__note">{{ t('protoB.legend.noLayer') }}</p>

    <button type="button" class="lg__disclose" :aria-expanded="display" @click="display = !display">{{ t('studio.panel.display') }}</button>
    <div v-if="display" class="lg__display">
      <label class="lg__opacity">
        <span>{{ t('studio.display.opacity') }}</span><bdi dir="ltr" class="b-num">{{ Math.round(studio.rasterOpacity * 100) }} %</bdi>
      </label>
      <v-slider v-model="studio.rasterOpacity" :min="0.1" :max="1" :step="0.05" color="primary" hide-details density="compact" :aria-label="t('studio.display.opacity')" />
      <Toggle v-model="studio.showSectors" :label="t('studio.display.sectors')" show-label />
      <p v-if="d.presentation.data.value?.antenna.half_power_beamwidth_deg" class="lg__note">{{ t('studio.display.beamwidth', { deg: d.presentation.data.value.antenna.half_power_beamwidth_deg }) }}</p>
    </div>
  </section>
</template>

<style scoped>
.lg {
  display: grid;
  gap: 10px;
  inline-size: 292px;
  padding: 10px 12px 12px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
}
.lg__head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-block: -2px;
}
.lg__layer {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  min-inline-size: 0;
  padding: 4px 8px;
  margin-inline-start: -8px;
  border-radius: 8px;
}
.lg__chev {
  flex: none;
  align-self: center;
  color: rgb(var(--v-theme-ink-3));
}
.lg__layer:hover,
.lg__layer--open {
  background: rgba(var(--v-theme-ink), 0.06);
}
.lg__layer:focus-visible,
.lg__disclose:focus-visible,
.lg-pill:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 1px;
}
.lg__layer-name {
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.lg__unit {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
}
.lg__carriers {
  inline-size: 100%;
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
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.lg__cats {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 12px;
  font-size: 13px;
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
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
}
.lg__sq {
  inline-size: 11px;
  block-size: 11px;
  border-radius: 3px;
  flex: none;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.18);
}
.lg__sq--clear {
  background: repeating-linear-gradient(45deg, transparent 0 2px, rgb(var(--v-theme-ink-3)) 2px 3px);
}
.lg__note {
  font-size: 12px;
  line-height: 1.4;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
.lg__note--warn {
  color: rgb(var(--v-theme-warning));
}
.lg__note--approx {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
  padding: 6px 8px;
  border-radius: 8px;
  border: 1px dashed rgb(var(--v-theme-warning));
  background: rgba(var(--v-theme-warning), 0.08);
}
.lg__disclose {
  justify-self: start;
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  text-decoration: underline;
  text-underline-offset: 3px;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.5);
}
.lg__display {
  display: grid;
  gap: 6px;
}
.lg__opacity {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
}
.lg-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  block-size: 40px;
  padding-inline: 12px 14px;
  border-radius: 999px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
  font-size: 14px;
  white-space: nowrap;
}
.lg-pill__title {
  font-weight: 600;
}
.lg-pill__unit {
  color: rgb(var(--v-theme-ink-3));
  font-size: 13px;
}
.lg-pill__ramp {
  inline-size: 56px;
  block-size: 8px;
  border-radius: 2px;
}
.lg-pill__carrier {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.lg__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
}
</style>
