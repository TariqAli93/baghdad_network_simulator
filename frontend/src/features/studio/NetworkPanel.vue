<script setup lang="ts">
import { Eye, EyeOff, RadioTower } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import { useStudioData } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const tab = ref<'network' | 'carriers' | 'display'>('network')

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const techById = computed(() => new Map((d.technologies.data.value ?? []).map((x) => [x.id, x])))
const ghz = (hz: number) => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)

function carrierColor(id: string): string {
  const c = d.carriers.value.find((x) => x.id === id)
  return colors.value[c?.preset ?? id] ?? '#888'
}

function transmitters(id: string): number {
  return studio.stations.filter((s) => s.enabled && s.carriers.find((c) => c.carrier_id === id)?.enabled).length
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <v-tabs v-model="tab" class="tw:shrink-0 tw:border-b tw:border-line">
      <v-tab value="network">{{ t('studio.panel.network') }}</v-tab>
      <v-tab value="carriers">{{ t('studio.panel.carriers') }}</v-tab>
      <v-tab value="display">{{ t('studio.panel.display') }}</v-tab>
    </v-tabs>

    <div v-if="tab === 'network'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <div class="tw:flex tw:items-baseline tw:justify-between tw:px-3 tw:pt-2.5 tw:pb-1">
        <h2 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.panel.stations') }}</h2>
        <span class="num tw:text-2xs tw:text-ink-3">{{ studio.stations.filter((s) => s.enabled).length }} / {{ studio.stations.length }}</span>
      </div>
      <ul role="listbox" :aria-label="t('studio.panel.stations')" class="tw:px-1.5 tw:pb-2">
        <li
          v-for="s in studio.stations"
          :key="s.station_id"
          role="option"
          :aria-selected="studio.selected === s.station_id"
          tabindex="0"
          class="stn-row tw:flex tw:cursor-pointer tw:items-center tw:gap-2 tw:rounded-control tw:px-2 tw:py-1.5"
          :class="{ 'stn-row--on': studio.selected === s.station_id, 'tw:opacity-55': !s.enabled }"
          @click="(studio.selected = s.station_id), (studio.inspectAt = null), (studio.selectedBuilding = null)"
          @keydown.enter="studio.selected = s.station_id"
        >
          <RadioTower :size="15" class="tw:shrink-0 tw:text-ink-3" />
          <span class="mono tw:w-12 tw:shrink-0 tw:text-xs tw:font-medium">{{ s.station_id }}</span>
          <span class="tw:flex tw:min-w-0 tw:flex-1 tw:flex-wrap tw:gap-1">
            <span
              v-for="c in s.carriers"
              :key="c.carrier_id"
              class="tw:inline-flex tw:items-center tw:gap-1 tw:rounded-sm tw:px-1 tw:text-2xs"
              :class="c.enabled ? 'tw:text-ink-2' : 'tw:text-ink-3 tw:line-through'"
              :title="c.carrier_id"
            >
              <span class="tw:size-1.5 tw:rounded-full" :style="{ background: carrierColor(c.carrier_id) }" />
              <bdi dir="ltr" class="num">{{ ghz(d.carriers.value.find((x) => x.id === c.carrier_id)?.frequency_hz ?? 0) }}</bdi>
            </span>
          </span>
          <span class="tw:shrink-0 tw:text-2xs tw:text-ink-3">{{ s.carriers_mode === 'explicit' ? t('studio.station.ownCarriers') : '' }}</span>
        </li>
      </ul>
    </div>

    <div v-else-if="tab === 'carriers'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-2">
      <ul class="tw:grid tw:gap-1">
        <li
          v-for="c in d.carriers.value"
          :key="c.id"
          class="tw:rounded-control tw:border tw:border-line tw:px-2.5 tw:py-2"
          :class="{ 'tw:opacity-55': !c.selected }"
        >
          <div class="tw:flex tw:items-center tw:gap-2">
            <span class="tw:size-2.5 tw:rounded-sm" :style="{ background: carrierColor(c.id) }" />
            <span class="tw:flex-1 tw:truncate tw:text-xs tw:font-medium">{{ c.label ?? c.id }}</span>
            <v-chip v-if="c.added" size="x-small">{{ t('studio.carriers.added') }}</v-chip>
          </div>
          <dl class="tw:mt-1 tw:grid tw:grid-cols-[auto_1fr] tw:gap-x-3 tw:text-2xs tw:text-ink-2">
            <dt class="tw:text-ink-3">{{ t('studio.carriers.frequency') }}</dt>
            <dd><Qty :value="ghz(c.frequency_hz)" unit="GHz" /></dd>
            <dt class="tw:text-ink-3">{{ t('studio.carriers.bandwidth') }}</dt>
            <dd><Qty :value="(c.bandwidth_hz / 1e6).toFixed(0)" unit="MHz" /></dd>
            <dt class="tw:text-ink-3">{{ t('studio.carriers.status') }}</dt>
            <dd><bdi dir="ltr">{{ techById.get(c.preset ?? c.id)?.status ?? '—' }}</bdi></dd>
          </dl>
          <p v-if="(c.preset ?? c.id).startsWith('c6g')" class="tw:mt-1 tw:text-2xs tw:text-class-custom">{{ t('studio.carriers.candidate6g') }}</p>
          <p v-else-if="techById.get(c.preset ?? c.id)?.status === 'assumed'" class="tw:mt-1 tw:text-2xs tw:text-warn">{{ t('studio.carriers.assumed') }}</p>
          <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.stations', { n: transmitters(c.id) }) }}</p>
        </li>
      </ul>
    </div>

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
  background: rgb(var(--v-theme-primary) / 0.1);
}
</style>
