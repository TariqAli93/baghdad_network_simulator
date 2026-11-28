<script setup lang="ts">
/**
 * Sites needed vs frequency: the sites the SINR greedy selected per band, one line per saved plan with its recorded
 * threshold, load and dataset variant (bns.app.evidence.sites_vs_frequency). Labelled "greedy, not a minimum"; a
 * plan that overrode a value is a sensitivity case (dashed).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetSitesVsFrequency } from '@/api/generated/analysis/analysis'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import { seriesCase, seriesPoints } from '@/features/planning/reevaluate'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const theme = useTheme()
const ui = useUiStore()
const data = useGetSitesVsFrequency({ query: { staleTime: 60_000 } })
const series = computed(() => data.data.value?.series ?? [])

function name(s: (typeof series.value)[number]): string {
  const c = seriesCase(s)
  return `${c.variant} · ${t('planning.freq.case', { threshold: c.threshold, load: c.load })}${s.sensitivity ? ` (${t('planning.freq.sensitivity')})` : ''}`
}

const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const palette = [c.primary, c['ink-2'], c.warning, c.success, c.error, c.info].filter(Boolean)
  return {
    grid: { left: 40, right: 16, top: series.value.length > 3 ? 64 : 40, bottom: 34 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'log', name: 'GHz', nameLocation: 'middle', nameGap: 20, logBase: 10, min: 1, max: 40 },
    yAxis: { type: 'value', name: t('planning.sites'), minInterval: 1, min: 0 },
    tooltip: { trigger: 'item' },
    series: series.value.map((s, i) => ({
      type: 'line' as const,
      name: name(s),
      data: seriesPoints(s),
      showSymbol: true,
      lineStyle: { width: 1.6, type: s.sensitivity ? ('dashed' as const) : ('solid' as const), color: palette[i % palette.length] },
      itemStyle: { color: palette[i % palette.length] },
    })),
  }
})
const pct = (v: number | null | undefined) => (v == null ? null : (v * 100).toFixed(1))
const reason = (p: { stopped_because: string | null; stopped_because_ar: string | null }) => (ui.lang === 'ar' ? (p.stopped_because_ar ?? p.stopped_because) : p.stopped_because)
</script>

<template>
  <div class="tw:grid tw:h-full tw:min-h-0 tw:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] tw:text-xs" data-testid="sites-vs-frequency">
    <figure class="tw:m-0 tw:flex tw:min-h-0 tw:min-w-0 tw:flex-col tw:border-e tw:border-line tw:p-2">
      <figcaption class="tw:flex tw:items-baseline tw:gap-2 tw:px-1 tw:text-2xs">
        <span class="tw:font-semibold tw:text-ink-2">{{ t('planning.freq.title') }}</span>
        <span class="tw:truncate tw:text-ink-3" data-testid="sites-vs-frequency-method">{{ t('planning.freq.method') }}</span>
      </figcaption>
      <p v-if="data.isPending.value" class="tw:p-3 tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="!series.length" class="tw:p-3 tw:text-ink-3">{{ t('planning.noPlans') }}</p>
      <Chart v-else :option="option" class="tw:min-h-0 tw:flex-1" export-name="sites-vs-frequency" />
    </figure>
    <div class="tw:min-h-0 tw:overflow-auto">
      <table class="tbl tw:w-full">
        <thead class="tw:sticky tw:top-0 tw:bg-surface-variant tw:text-ink-2">
          <tr>
            <th class="tw:ps-3 tw:pe-1 tw:py-1 tw:text-start tw:font-medium">{{ t('planning.freq.plan') }}</th>
            <th class="tw:px-1 tw:text-end tw:font-medium">GHz</th>
            <th class="tw:px-1 tw:text-end tw:font-medium">{{ t('planning.sites') }}</th>
            <th class="tw:px-1 tw:text-end tw:font-medium">{{ t('planning.coverage') }}</th>
            <th class="tw:pe-3 tw:ps-1 tw:text-start tw:font-medium">{{ t('planning.stop') }}</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="s in series" :key="s.run">
            <tr v-for="(p, i) in s.points" :key="`${s.run}-${p.scenario_id}`">
              <td class="tw:ps-3 tw:pe-1 tw:py-0.5" :title="s.run">
                <template v-if="i === 0">
                  <bdi dir="ltr" class="mono tw:text-2xs">{{ seriesCase(s).variant }}</bdi>
                  <span class="tw:block tw:text-2xs tw:text-ink-3">{{ t('planning.freq.case', { threshold: seriesCase(s).threshold, load: seriesCase(s).load }) }} · {{ s.profile }} · {{ s.backend }}</span>
                  <span v-if="s.sensitivity" class="tw:block tw:text-2xs tw:text-class-sensitivity">{{ t('planning.freq.sensitivity') }}</span>
                </template>
              </td>
              <td class="tw:px-1 tw:text-end"><Qty :value="p.frequency_ghz" /></td>
              <td class="tw:px-1 tw:text-end tw:font-semibold"><span class="num">{{ p.sites }}</span></td>
              <td class="tw:px-1 tw:text-end"><Qty :value="pct(p.coverage)" unit="%" /></td>
              <td class="tw:pe-3 tw:ps-1 tw:text-2xs tw:text-ink-2">{{ reason(p) ?? '—' }}</td>
            </tr>
          </template>
        </tbody>
      </table>
      <p class="tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('planning.freq.note') }}</p>
    </div>
  </div>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
}
</style>
