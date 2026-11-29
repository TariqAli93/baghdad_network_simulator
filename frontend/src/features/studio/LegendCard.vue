<script setup lang="ts">
/**
 * The Studio's legend (Atlas, issue 6) is the map's view control: which result layer and which carrier the map shows,
 * the layer's scale (RampLegend: the backend's ramp with its unit, "no path", transparent indoor cells, clamped / run
 * range / approximate / stale notes) and the display options (result opacity, sector bearings). It sits at the free
 * map's start corner above the results sheet, never over a sheet, and folds into a pill.
 */
import { ChevronDown } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import Toggle from '@/components/Toggle.vue'
import type { Scale } from '@/features/map/raster'
import RampLegend from '@/features/map/RampLegend.vue'
import CarrierSwitch from '@/features/studio/CarrierSwitch.vue'
import { useStudioData } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'
import { ghz } from '@/lib/format'

const props = defineProps<{ scale: Scale | null; layer: string | null; layers: string[]; noPath: string; clamped: boolean; runRange: boolean; approximate: boolean; stale: boolean }>()
const open = defineModel<boolean>('open', { default: true })
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const display = ref(false)

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const carriers = computed(() =>
  studio.selectedCarriers.map((c, i) => ({ value: c.id, label: ghz(c.frequency_hz), swatch: colors.value[c.preset] ?? '#888', title: `${c.label ?? c.id} · ${ghz(c.frequency_hz)} GHz${i < 5 ? ` (${i + 1})` : ''}` })),
)
const shown = computed(() => studio.selectedCarriers.find((c) => c.id === studio.carrier) ?? null)
const title = computed(() => {
  const layer = props.layer ? t(`studio.layers.${props.layer}`) : t('studio.layers.none')
  return shown.value ? `${layer} · ${ghz(shown.value.frequency_hz)} GHz` : layer
})
const opacityPct = computed(() => Math.round(studio.rasterOpacity * 100))
</script>

<template>
  <RampLegend
    v-model:open="open"
    :scale="scale"
    :title="title"
    :no-path="noPath"
    :clamped="clamped"
    :run-range="runRange"
    :approximate="approximate"
    :stale="stale"
    testid="map-legend"
  >
    <template #title>
      <v-menu location="top start" max-height="420">
        <template #activator="{ props: menu, isActive }">
          <button v-bind="menu" type="button" class="lc__layer" :class="{ 'lc__layer--open': isActive }" :disabled="!layers.length" :aria-label="`${t('studio.layer')}: ${layer ? t(`studio.layers.${layer}`) : t('studio.layers.none')}`" data-testid="layer-menu">
            <span class="lc__name">{{ layer ? t(`studio.layers.${layer}`) : t('studio.layers.none') }}</span>
            <bdi v-if="scale?.unit" dir="ltr" class="lc__unit">{{ scale.unit }}</bdi>
            <ChevronDown :size="14" class="lc__chev" aria-hidden="true" />
          </button>
        </template>
        <div class="at-pop lc__pop">
          <p class="at-pop__head">{{ t('studio.layer') }}</p>
          <v-list density="compact" bg-color="transparent" :aria-label="t('studio.layer')">
            <v-list-item v-for="l in layers" :key="l" :active="l === studio.layer" :data-layer="l" @click="studio.layer = l">
              <span class="lc__item">{{ t(`studio.layers.${l}`) }}</span>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
    </template>
    <template #controls>
      <CarrierSwitch v-if="carriers.length" :model-value="studio.carrier" :options="carriers" :label="t('studio.carrier')" testid="carrier-switch" @update:model-value="(v) => (studio.carrier = v)" />
    </template>
    <button type="button" class="lc__disclose" :aria-expanded="display" data-testid="legend-display" @click="display = !display">{{ t('studio.legend.display') }}</button>
    <div v-if="display" class="lc__display">
      <label class="lc__opacity" for="studio-opacity">
        <span>{{ t('studio.display.opacity') }}</span><bdi dir="ltr" class="num">{{ opacityPct }} %</bdi>
      </label>
      <v-slider id="studio-opacity" v-model="studio.rasterOpacity" :min="0.1" :max="1" :step="0.05" color="primary" hide-details density="compact" :aria-label="t('studio.display.opacity')" />
      <Toggle v-model="studio.showSectors" :label="t('studio.display.sectors')" show-label testid="show-sectors" />
      <p v-if="d.presentation.data.value?.antenna.half_power_beamwidth_deg" class="at-note">{{ t('studio.display.beamwidth', { deg: d.presentation.data.value.antenna.half_power_beamwidth_deg }) }}</p>
    </div>
  </RampLegend>
</template>

<style scoped>
.lc__layer {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  min-inline-size: 0;
  margin-inline-start: -8px;
  padding: 4px 8px;
  border-radius: 8px;
}
.lc__layer:hover:not(:disabled),
.lc__layer--open {
  background: rgba(var(--v-theme-ink), 0.06);
}
.lc__name {
  overflow: hidden;
  font-size: 0.9375rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.lc__unit {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.lc__chev {
  flex: none;
  align-self: center;
  color: rgb(var(--v-theme-ink-3));
}
.lc__item {
  font-size: 0.875rem;
}
.lc__disclose {
  justify-self: start;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.5);
  text-underline-offset: 3px;
}
.lc__display {
  display: grid;
  gap: 6px;
}
.lc__opacity {
  display: flex;
  justify-content: space-between;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
/* a long list scrolls inside its popover (it never runs past the window) */
.lc__pop {
  max-block-size: min(420px, calc(100dvh - 96px));
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
