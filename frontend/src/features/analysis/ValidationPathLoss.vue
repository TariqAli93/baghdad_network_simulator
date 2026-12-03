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
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import { tooltip } from '@/features/analysis/chart'
import { useAnalysisStore } from '@/features/analysis/store'

/** `available`: the comparison's cells.csv is on this computer (git-ignored; a clean installation has none) */
const props = defineProps<{ folder: string; available: boolean; bandLabel: (id: string) => string }>()
const { t } = useI18n()
const store = useAnalysisStore()
const theme = useTheme()
const cells = useGetTr38901Cells(computed(() => props.folder), { query: { enabled: computed(() => !!props.folder && props.available), staleTime: Infinity } })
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
const bandOptions = computed(() => bands.value.map((b) => ({ value: b, label: props.bandLabel(b), ltr: true })))
const option = computed<ChartOption>(() => {
  const lut = presentation.data.value?.colormaps.diverging ?? []
  const c = theme.current.value.colors as Record<string, string>
  const tone: Record<string, string> = { LOS: lut[40] ?? '#2a78d6', NLOS: lut[215] ?? '#e34948' }
  const sel = groups.value.filter((g) => g.model === store.trModel && g.band === store.trBand)
  return {
    grid: { left: 48, right: 16, top: 40, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'log', name: t('analysis.validation.pathloss.distance'), nameLocation: 'middle', nameGap: 24, min: 10 },
    yAxis: { type: 'value', name: 'dB', scale: true, inverse: false },
    tooltip: tooltip(c, { trigger: 'item' }),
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
  <figure class="pl" data-testid="tr-pathloss">
    <div class="pl__head">
      <figcaption class="pl__cap">{{ t('analysis.validation.pathloss.title', { model: store.trModel ?? '' }) }}</figcaption>
      <Segmented v-if="bands.length" :model-value="store.trBand ?? ''" :options="bandOptions" :label="t('analysis.validation.tr.band')" size="sm" testid="tr-band" @update:model-value="(b) => (store.trBand = b)" />
    </div>
    <StateBlock v-if="!available" kind="empty" :title="t('analysis.validation.pathloss.none')" compact plain />
    <StateBlock v-else-if="cells.isPending.value" kind="loading" :title="t('analysis.validation.pathloss.loading')" compact plain />
    <StateBlock v-else-if="cells.error.value" kind="empty" :title="t('analysis.validation.pathloss.none')" compact plain />
    <Chart v-else :option="option" height="280px" :export-name="`tr38901-pathloss-${store.trModel}-${store.trBand}`" :label="t('analysis.validation.pathloss.title', { model: store.trModel ?? '' })" />
    <p class="at-note">{{ t('analysis.validation.pathloss.note') }}</p>
  </figure>
</template>

<style scoped>
.pl {
  display: grid;
  gap: 4px;
  margin: 0;
}
.pl__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.pl__cap {
  font-size: 0.8125rem;
  font-weight: 600;
}
</style>
