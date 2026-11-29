<script setup lang="ts">
import { Eye, EyeOff, RadioTower } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import CarriersPanel from '@/features/studio/CarriersPanel.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { usePlacement } from '@/features/studio/placement'
import SettingsPanel from '@/features/studio/SettingsPanel.vue'
import StationSources from '@/features/studio/StationSources.vue'
import { onCarrier, useStudioStore } from '@/features/studio/store'
import { ghz } from '@/lib/format'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const tab = ref<'network' | 'carriers' | 'settings' | 'display'>('network')
// the station distribution asked for from another screen lives in the network tab (StationSources opens it)
watch(
  () => studio.request,
  (r) => {
    if (r === 'distribute') tab.value = 'network'
  },
  { immediate: true },
)

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const flagged = computed(() => new Set([...design.errors.value, ...design.warnings.value].map((i) => i.station).filter(Boolean)))

// adding by coordinates: the keyboard and numeric alternative to clicking the map (the core places the station)
const placement = usePlacement()
const at = ref({ lat: '', lon: '' })
async function addAt(): Promise<void> {
  const lat = Number(at.value.lat)
  const lon = Number(at.value.lon)
  if (Number.isFinite(lat) && Number.isFinite(lon) && at.value.lat !== '' && at.value.lon !== '') await placement.add(lon, lat)
}

function pick(id: string, e: MouseEvent | KeyboardEvent): void {
  studio.select(id, e.shiftKey ? 'range' : e.ctrlKey || e.metaKey ? 'toggle' : 'replace')
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <v-tabs v-model="tab" class="tw:shrink-0 tw:border-b tw:border-line" density="compact">
      <v-tab value="network" data-testid="tab-network">{{ t('studio.panel.network') }}</v-tab>
      <v-tab value="carriers" data-testid="tab-carriers">{{ t('studio.panel.carriers') }}</v-tab>
      <v-tab value="settings" data-testid="tab-settings">{{ t('studio.settings.tab') }}</v-tab>
      <v-tab value="display">{{ t('studio.panel.display') }}</v-tab>
    </v-tabs>

    <div v-if="tab === 'network'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <div class="tw:flex tw:items-baseline tw:justify-between tw:px-3 tw:pt-2.5 tw:pb-1">
        <h2 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.panel.stations') }}</h2>
        <span class="num tw:text-2xs tw:text-ink-3">{{ studio.stations.filter((s) => s.enabled).length }} / {{ studio.stations.length }}</span>
      </div>
      <p class="tw:px-3 tw:pb-1 tw:text-2xs tw:text-ink-3">{{ t('studio.station.selectHint') }}</p>
      <ul role="listbox" aria-multiselectable="true" :aria-label="t('studio.panel.stations')" class="tw:px-1.5 tw:pb-2" data-testid="station-list">
        <li
          v-for="s in studio.stations"
          :key="s.station_id"
          role="option"
          :aria-selected="studio.selected.includes(s.station_id)"
          tabindex="0"
          class="stn-row tw:flex tw:cursor-pointer tw:items-center tw:gap-2 tw:rounded-control tw:px-2 tw:py-1.5"
          :class="{ 'stn-row--on': studio.selected.includes(s.station_id), 'tw:opacity-55': !s.enabled }"
          :data-station="s.station_id"
          @click="(e) => pick(s.station_id, e)"
          @keydown.enter="(e) => pick(s.station_id, e)"
          @keydown.space.prevent="(e) => pick(s.station_id, e)"
        >
          <RadioTower :size="15" class="tw:shrink-0" :class="s.mount === 'rooftop' ? 'tw:text-ink-3' : 'tw:text-warn'" />
          <span class="mono tw:w-12 tw:shrink-0 tw:text-xs tw:font-medium">{{ s.station_id }}</span>
          <span class="tw:flex tw:min-w-0 tw:flex-1 tw:flex-wrap tw:gap-1">
            <span
              v-for="c in d.carriers.value.filter((c) => c.selected !== false || (s.carriers ?? []).some((e) => e.carrier_id === c.id))"
              :key="c.id"
              class="tw:inline-flex tw:items-center tw:gap-1 tw:rounded-sm tw:px-1 tw:text-2xs"
              :class="onCarrier(s, c.id) ? 'tw:text-ink-2' : 'tw:text-ink-3 tw:line-through'"
              :title="c.id"
            >
              <span class="tw:size-1.5 tw:rounded-full" :style="{ background: colors[c.preset] ?? '#888' }" />
              <bdi dir="ltr" class="num">{{ ghz(c.frequency_hz) }}</bdi>
            </span>
          </span>
          <span v-if="flagged.has(s.station_id)" class="tw:shrink-0 tw:text-2xs tw:text-warn" aria-hidden="true">!</span>
          <span class="tw:shrink-0 tw:text-2xs tw:text-ink-3">{{ s.carriers != null ? t('studio.station.ownCarriers') : '' }}</span>
        </li>
      </ul>
      <form class="tw:mx-3 tw:mb-3 tw:grid tw:grid-cols-[1fr_1fr_auto] tw:items-end tw:gap-1.5" :aria-label="t('studio.station.addAt')" @submit.prevent="addAt">
        <v-text-field v-model="at.lat" :label="t('studio.station.lat')" inputmode="decimal" dir="ltr" data-testid="add-lat" />
        <v-text-field v-model="at.lon" :label="t('studio.station.lon')" inputmode="decimal" dir="ltr" data-testid="add-lon" />
        <v-btn type="submit" size="small" variant="outlined" height="36" :loading="placement.busy.value" data-testid="add-at">{{ t('studio.station.add') }}</v-btn>
      </form>
      <p v-if="placement.message.value" class="tw:mx-3 tw:mb-2 tw:text-2xs tw:text-bad" role="alert" data-testid="placement-message">{{ placement.message.value }}</p>
      <StationSources />
    </div>

    <div v-else-if="tab === 'carriers'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto"><CarriersPanel /></div>
    <div v-else-if="tab === 'settings'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto"><SettingsPanel /></div>

    <div v-else class="tw:grid tw:content-start tw:gap-4 tw:p-3">
      <div>
        <div class="tw:mb-1 tw:text-xs tw:text-ink-2">{{ t('studio.fill.label') }}</div>
        <v-btn-toggle v-model="studio.fill" mandatory class="tw:w-full">
          <v-btn value="plain" class="tw:flex-1">{{ t('studio.fill.plain') }}</v-btn>
          <v-btn value="height" class="tw:flex-1">{{ t('studio.fill.height') }}</v-btn>
          <v-btn value="category" class="tw:flex-1">{{ t('studio.fill.category') }}</v-btn>
        </v-btn-toggle>
      </div>
      <div>
        <div class="tw:mb-1 tw:flex tw:justify-between tw:text-xs tw:text-ink-2">
          <span>{{ t('studio.display.opacity') }}</span><span class="num">{{ Math.round(studio.rasterOpacity * 100) }}%</span>
        </div>
        <v-slider v-model="studio.rasterOpacity" :min="0.1" :max="1" :step="0.05" :aria-label="t('studio.display.opacity')" />
      </div>
      <div>
        <div class="tw:mb-1 tw:text-xs tw:text-ink-2">{{ t('studio.display.range') }}</div>
        <v-btn-toggle v-model="studio.rangeMode" mandatory class="tw:w-full">
          <v-btn value="fixed" class="tw:flex-1">{{ t('studio.display.rangeFixed') }}</v-btn>
          <v-btn value="run" class="tw:flex-1">{{ t('studio.display.rangeRun') }}</v-btn>
        </v-btn-toggle>
      </div>
      <v-switch v-model="studio.showSectors" :label="t('studio.display.sectors')">
        <template #prepend><component :is="studio.showSectors ? Eye : EyeOff" :size="15" /></template>
      </v-switch>
      <p v-if="d.presentation.data.value?.antenna.half_power_beamwidth_deg" class="tw:text-2xs tw:text-ink-3">
        {{ t('studio.display.beamwidth', { deg: d.presentation.data.value.antenna.half_power_beamwidth_deg }) }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.stn-row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.stn-row--on,
.stn-row--on:hover {
  background: rgba(var(--v-theme-primary), 0.1);
}
</style>
