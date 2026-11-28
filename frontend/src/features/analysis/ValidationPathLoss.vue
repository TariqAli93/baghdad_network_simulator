<script setup lang="ts">
/**
 * TR 38.901 figure from the recorded data (cells.csv of a saved comparison): traced and TR 38.901 path loss of every
 * outdoor cell against the 2D distance, LOS and NLOS, for one model and band. Model-to-model (category 2), not a
 * validation against measurements.
 */
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetTr38901Cells } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import { useAnalysisStore } from '@/features/analysis/store'

const props = defineProps<{ folder: string; bandLabel: (id: string) => string }>()
const { t } = useI18n()
const store = useAnalysisStore()
const theme = useTheme()
const cells = useGetTr38901Cells(computed(() => props.folder), { query: { enabled: computed(() => !!props.folder), staleTime: Infinity } })
const presentation = useGetPresentation({ query: { staleTime: Infinity } })

type Group = { model: string; band: string; class: string; d2d_m: number[]; traced_db: (number | null)[]; model_db: (number | null)[] }
const groups = computed(() => (cells.data.value?.groups ?? []) as unknown as Group[])
const bands = computed(() => [...new Set(groups.value.map((g) => g.band))])
watch(
  bands,
  (b) => {
    if (b.length && !b.includes(store.trBand ?? '')) store.trBand = b.includes('nr_3500') ? 'nr_3500' : b[0]!
  },
  { immediate: true },
)
const option = computed<ChartOption>(() => {
  const lut = presentation.data.value?.colormaps.diverging ?? []
  const c = theme.current.value.colors as Record<string, string>
  const tone: Record<string, string> = { LOS: lut[40] ?? '#2a78d6', NLOS: lut[215] ?? '#e34948' }
  const sel = groups.value.filter((g) => g.model === store.trModel && g.band === store.trBand)
  return {
    grid: { left: 48, right: 16, top: 40, bottom: 36 },
    legend: { top: 0 },
    xAxis: { type: 'log', name: t('analysis.validation.pathloss.distance'), nameLocation: 'middle', nameGap: 22, min: 10 },
    yAxis: { type: 'value', name: 'dB', scale: true, inverse: false },
    tooltip: { trigger: 'item' },
    series: sel.flatMap((g) => [
      {
        type: 'scatter' as const,
        name: `${t('analysis.validation.pathloss.traced')} ${g.class}`,
        symbolSize: 3,
        itemStyle: { color: tone[g.class], opacity: 0.6 },
        data: g.d2d_m.map((d, i) => [d, g.traced_db[i]]).filter(([d, v]) => v !== null && (d as number) > 0),
      },
      {
        type: 'scatter' as const,
        name: `TR 38.901 ${g.class}`,
        symbolSize: 2,
        itemStyle: { color: g.class === 'LOS' ? c.ink : c['ink-3'], opacity: 0.8 },
        data: g.d2d_m.map((d, i) => [d, g.model_db[i]]).filter(([d, v]) => v !== null && (d as number) > 0),
      },
    ]),
  }
})
</script>

<template>
  <figure class="tw:m-0 tw:border-t tw:border-line" data-testid="tr-pathloss">
    <div class="tw:flex tw:flex-wrap tw:items-center tw:justify-between tw:gap-2 tw:pe-4">
      <figcaption class="an-sect">{{ t('analysis.validation.pathloss.title', { model: store.trModel ?? '' }) }}</figcaption>
      <v-btn-toggle v-if="bands.length" v-model="store.trBand" mandatory density="compact" :aria-label="t('analysis.validation.tr.band')">
        <v-btn v-for="b in bands" :key="b" :value="b" height="26" class="tw:text-xs">{{ bandLabel(b) }}</v-btn>
      </v-btn-toggle>
    </div>
    <p v-if="cells.isPending.value" class="tw:px-4 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <p v-else-if="cells.error.value" class="tw:px-4 tw:text-xs tw:text-ink-3">{{ t('analysis.validation.pathloss.none') }}</p>
    <Chart v-else :option="option" height="280px" :export-name="`tr38901-pathloss-${store.trModel}-${store.trBand}`" />
    <p class="tw:px-4 tw:pb-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.pathloss.note') }}</p>
  </figure>
</template>
