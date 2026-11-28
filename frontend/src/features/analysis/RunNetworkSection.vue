<script setup lang="ts">
/**
 * A multi-site run's network against each site alone, the additions that lowered coverage and the coverage growth in
 * the given order, as the run recorded them (GET /analysis/runs/{id}/network). Every non-serving sector interferes:
 * an added site is never assumed to help, and the table shows where one did not.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRunNetwork } from '@/api/generated/analysis/analysis'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import { ghz, pct } from '@/features/analysis/runs'
import '@/features/analysis/sheet.css'

const props = defineProps<{ runId: string; colors: Record<string, string> }>()
const { t } = useI18n()
const net = useGetRunNetwork(computed(() => props.runId), { query: { enabled: computed(() => !!props.runId), staleTime: Infinity } })
const data = computed(() => (net.data.value?.available ? net.data.value : null))

const colorOf = (id: string) => props.colors[id.split('.')[0]!] ?? props.colors[id] ?? '#888888'
const growth = computed<ChartOption>(() => {
  const carriers = data.value?.carriers ?? []
  const n = Math.max(1, ...carriers.map((c) => c.growth.length))
  return {
    grid: { left: 44, right: 16, top: 36, bottom: 32 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'value', name: t('analysis.network.sitesAxis'), nameLocation: 'middle', nameGap: 20, min: 1, max: n, minInterval: 1 },
    yAxis: { type: 'value', name: '%', min: 0, max: 100 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) },
    series: carriers.map((c) => ({
      type: 'line' as const,
      name: `${ghz(c.frequency_hz)} GHz`,
      data: c.growth.map((g, i) => [i + 1, g.coverage == null ? null : Number(g.coverage) * 100]),
      showSymbol: true,
      lineStyle: { width: 1.6, color: colorOf(c.carrier) },
      itemStyle: { color: colorOf(c.carrier) },
    })),
  }
})
const lowered = (c: { additions_that_lowered_coverage: unknown[] }) =>
  c.additions_that_lowered_coverage.map((x) => x as { added_site?: string; change?: number }).filter((x) => x && typeof x.change === 'number')
</script>

<template>
  <section v-if="data" class="tw:border-b tw:border-line" aria-labelledby="an-network" data-testid="run-network">
    <h2 id="an-network" class="an-sect">{{ t('analysis.network.title') }}</h2>
    <div class="tw:overflow-x-auto">
      <table class="an-table">
        <thead>
          <tr>
            <th>{{ t('analysis.bands.carrier') }}</th>
            <th class="an-num">{{ t('analysis.network.network') }}</th>
            <th v-for="s in data.sites" :key="s" class="an-num"><bdi dir="ltr" class="mono">{{ s }}</bdi> {{ t('analysis.network.alone') }}</th>
            <th>{{ t('analysis.network.lowered') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in data.carriers" :key="c.carrier">
            <td><span class="tw:flex tw:items-center tw:gap-2"><span class="an-swatch" :style="{ '--sw': colorOf(c.carrier) }" aria-hidden="true" /><Qty :value="ghz(c.frequency_hz)" unit="GHz" /></span></td>
            <td class="an-num tw:font-semibold"><Qty :value="pct(c.network_coverage)" unit="%" /></td>
            <td v-for="(a, i) in c.sites_alone" :key="i" class="an-num"><Qty :value="pct(a.coverage as number | null)" unit="%" /></td>
            <td class="tw:whitespace-normal" :class="lowered(c).length ? 'tw:text-warn' : 'tw:text-ink-3'">
              <template v-if="lowered(c).length">
                <span v-for="(x, i) in lowered(c)" :key="i" class="tw:me-2 tw:inline-flex tw:gap-1"><bdi dir="ltr" class="mono">#{{ x.added_site }}</bdi><Qty :value="x.change! * 100" :digits="1" unit="pt" signed /></span>
              </template>
              <template v-else>{{ t('analysis.network.noneLowered') }}</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <figure class="tw:m-0 tw:border-t tw:border-line">
      <figcaption class="an-sect">{{ t('analysis.network.growth') }}</figcaption>
      <Chart :option="growth" height="230px" export-name="coverage-growth" />
    </figure>
    <p class="tw:px-4 tw:pb-3 tw:text-2xs tw:text-ink-3">{{ t('analysis.network.note') }}</p>
  </section>
</template>
