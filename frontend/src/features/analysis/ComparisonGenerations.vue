<script setup lang="ts">
/**
 * Comparison › generations in one run: every carrier of a saved network run side by side (recorded network
 * summaries), the CDFs of SINR and Shannon rate the backend computes over the outdoor cells, coverage per carrier,
 * and the by-generation summary of mixed networks. Nothing is recomputed here.
 */
import { useQueries } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { ComparisonCdf, RunCarrier } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import { ApiError, api } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import RunContext from '@/features/analysis/RunContext.vue'
import RunNetworkSection from '@/features/analysis/RunNetworkSection.vue'
import { cdfPoints } from '@/features/analysis/compare'
import { criterion, db, ghz, mbps, mhz, pct } from '@/features/analysis/runs'
import '@/features/analysis/sheet.css'

const props = defineProps<{ runId: string }>()
const { t } = useI18n()
const theme = useTheme()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

const run = useGetRun(computed(() => props.runId), { query: { enabled: computed(() => !!props.runId), ...FOREVER } })
const presentation = useGetPresentation({ query: FOREVER })

const carriers = computed(() => run.data.value?.carriers ?? [])
const network = computed(() => carriers.value.filter((c) => c.network))
const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const color = (c: RunCarrier) => colors.value[c.preset ?? c.id] ?? colors.value[c.id] ?? '#888888'
const label = (c: RunCarrier) => `${ghz(c.frequency_hz)} GHz${c.custom ? ` · ${mhz(c.bandwidth_hz)} MHz` : ''}`
const hasCandidate6g = computed(() => carriers.value.some((c) => c.generation === '6g' || c.status === 'candidate'))
const statusKey = (s: string | null) => (s === 'deployed' || s === 'assumed' || s === 'candidate' ? s : null)

// CDFs from the backend (bns.app.results.comparison_cdf over the outdoor cells: unreached cells at the SINR floor,
// positive rates only for the logarithmic axis, shares of all cells with a value)
function distributions(metric: 'sinr_db' | 'rate_bps') {
  return useQueries({
    queries: computed(() =>
      network.value.map((c) => ({
        queryKey: ['comparison-cdf', props.runId, c.id, metric],
        ...FOREVER,
        queryFn: ({ signal }: { signal: AbortSignal }) =>
          api.get<ComparisonCdf>(`/api/v1/analysis/runs/${encodeURIComponent(props.runId)}/cdf/${encodeURIComponent(c.id)}/${metric}`, undefined, signal),
      })),
    ),
  })
}
const sinr = distributions('sinr_db')
const rate = distributions('rate_bps')
const cdfLoading = computed(() => [...sinr.value, ...rate.value].some((r) => r.isPending))
const cdfError = computed(() => {
  const e = [...sinr.value, ...rate.value].find((r) => r.error)?.error
  return e ? (e instanceof Error ? e.message : String(e)) : null
})

function cdfOption(results: { data?: ComparisonCdf }[], scale: number, unit: string, log: boolean): ChartOption {
  return {
    grid: { left: 44, right: 18, top: network.value.length > 4 ? 52 : 36, bottom: 30 },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 4, scale: true },
    yAxis: { type: 'value', min: 0, max: 1, splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
    series: results.flatMap((r, i) => {
      const c = network.value[i]
      if (!r.data || !c) return []
      return [
        {
          type: 'line' as const,
          name: label(c),
          showSymbol: false,
          step: 'end' as const,
          lineStyle: { width: 1.6, color: color(c), type: c.custom ? ('dashed' as const) : ('solid' as const) },
          itemStyle: { color: color(c) },
          data: cdfPoints(r.data, scale, log),
        },
      ]
    }),
  }
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false))
const ink2 = computed(() => (theme.current.value.colors as Record<string, string>)['ink-2'] ?? '#4a5261')
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true))

const coverageOption = computed<ChartOption>(() => ({
  grid: { left: 44, right: 18, top: 40, bottom: 30 },
  legend: { show: false },
  xAxis: { type: 'category', name: 'GHz', nameGap: 6, data: network.value.map((c) => ghz(c.frequency_hz)), axisTick: { show: false }, axisLabel: { interval: 0 } },
  yAxis: { type: 'value', min: 0, max: 100, name: '%', splitNumber: 4 },
  tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) },
  series: [
    {
      type: 'bar' as const,
      name: t('analysis.bands.coverage'),
      barMaxWidth: 34,
      label: { show: true, position: 'top' as const, fontSize: 10, formatter: '{c}', color: ink2.value, textBorderWidth: 0 },
      data: network.value.map((c) => ({
        value: Number(pct(c.network?.coverage_fraction) ?? Number.NaN),
        itemStyle: c.custom ? { color: color(c), opacity: 0.55, borderColor: color(c), borderType: 'dashed' as const, borderWidth: 1 } : { color: color(c) },
      })),
    },
  ],
}))

function barOption(values: (number | null)[], unit: string, digits: number): ChartOption {
  return {
    grid: { left: 44, right: 18, top: 40, bottom: 30 },
    legend: { show: false },
    xAxis: { type: 'category', name: 'GHz', nameGap: 6, data: network.value.map((c) => ghz(c.frequency_hz)), axisTick: { show: false }, axisLabel: { interval: 0 } },
    yAxis: { type: 'value', name: unit, splitNumber: 4, scale: true },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(digits)} ${unit}` : String(v)) },
    series: [
      {
        type: 'bar' as const,
        barMaxWidth: 34,
        label: { show: true, position: 'top' as const, fontSize: 10, formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? p.value.toFixed(digits) : ''), color: ink2.value, textBorderWidth: 0 },
        data: network.value.map((c, i) => ({ value: values[i] ?? Number.NaN, itemStyle: { color: color(c), opacity: c.custom ? 0.55 : 1 } })),
      },
    ],
  }
}
const rxOption = computed(() => barOption(network.value.map((c) => c.network?.rx_power_dbm_median ?? null), 'dBm', 1))
const sinrBarOption = computed(() => barOption(network.value.map((c) => c.network?.sinr_db_median ?? null), 'dB', 1))

const generations = computed(() => run.data.value?.generations ?? [])
const errorText = computed(() => {
  const e = run.error.value
  if (!e) return null
  return e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
})
</script>

<template>
  <div class="tw:h-full tw:overflow-auto tw:bg-surface">
    <p v-if="!runId" class="tw:p-6 tw:text-xs tw:text-ink-3">{{ t('analysis.noRuns') }}</p>
    <div v-else-if="errorText" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
      <span class="tw:text-bad">{{ t('analysis.loadFailed', { message: errorText }) }}</span>
      <v-btn size="small" variant="outlined" @click="run.refetch()">{{ t('common.retry') }}</v-btn>
    </div>
    <div v-else-if="!run.data.value" class="tw:p-6 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</div>

    <template v-else>
      <RunContext :run="run.data.value" />

      <!-- band table -->
      <section class="tw:border-b tw:border-line" aria-labelledby="an-bands">
        <h2 id="an-bands" class="an-sect">{{ t('analysis.bands.title') }}</h2>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('analysis.bands.carrier') }}</th>
                <th class="an-num">{{ t('analysis.bands.bandwidth') }}</th>
                <th>{{ t('analysis.bands.status') }}</th>
                <th class="an-num">{{ t('analysis.bands.coverage') }}</th>
                <th>{{ t('analysis.bands.criterion') }}</th>
                <th class="an-num">{{ t('analysis.bands.sinrMedian') }}</th>
                <th class="an-num">{{ t('analysis.bands.sinrP5') }}</th>
                <th class="an-num">{{ t('analysis.bands.rxMedian') }}</th>
                <th class="an-num">{{ t('analysis.bands.rateMedian') }}</th>
                <th class="an-num">{{ t('analysis.bands.rateP5') }}</th>
                <th class="an-num">{{ t('analysis.bands.rate3gppP5') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in carriers" :key="c.id">
                <td>
                  <span class="tw:flex tw:items-center tw:gap-2">
                    <span class="an-swatch" :class="{ 'an-swatch--custom': c.custom }" :style="{ '--sw': color(c) }" aria-hidden="true" />
                    <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
                    <bdi dir="ltr" class="tw:max-w-[14rem] tw:truncate tw:text-ink-3">{{ c.label ?? c.id }}</bdi>
                    <span v-if="c.custom" class="an-tag">{{ t('analysis.bands.custom') }}</span>
                  </span>
                </td>
                <td class="an-num"><Qty :value="mhz(c.bandwidth_hz)" unit="MHz" /></td>
                <td class="tw:text-ink-2">{{ statusKey(c.status) ? t(`analysis.status.${statusKey(c.status)}`) : (c.status ?? '—') }}</td>
                <template v-if="c.network">
                  <td class="an-num tw:font-semibold"><Qty :value="pct(c.network.coverage_fraction)" unit="%" /></td>
                  <td class="tw:text-ink-3"><bdi dir="ltr" class="num">{{ criterion(c.network) ?? '—' }}</bdi></td>
                  <td class="an-num"><Qty :value="db(c.network.sinr_db_median)" unit="dB" /></td>
                  <td class="an-num"><Qty :value="db(c.network.sinr_db_p5)" unit="dB" /></td>
                  <td class="an-num"><Qty :value="db(c.network.rx_power_dbm_median)" unit="dBm" /></td>
                  <td class="an-num"><Qty :value="mbps(c.network.rate_median_bps)" unit="Mbit/s" /></td>
                  <td class="an-num tw:font-semibold"><Qty :value="mbps(c.network.rate_p5_bps)" unit="Mbit/s" /></td>
                  <td class="an-num">
                    <span class="tw:inline-flex tw:items-center tw:gap-1" :title="c.network.rate_3gpp_model ?? ''">
                      <span v-if="c.network.rate_3gpp_caveat" class="an-tag an-tag--warn" :title="t('analysis.bands.approx')">≈</span>
                      <Qty :value="mbps(c.network.rate_3gpp_p5_bps)" unit="Mbit/s" />
                    </span>
                  </td>
                </template>
                <td v-else colspan="8" class="tw:text-ink-3">{{ t('analysis.bands.noNetwork') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul class="tw:grid tw:list-none tw:gap-0.5 tw:px-4 tw:py-2 tw:text-2xs tw:text-ink-3">
          <li v-if="hasCandidate6g">{{ t('analysis.notes.candidate6g') }}</li>
          <li>{{ t('analysis.notes.shannon') }}</li>
          <li v-if="network.some((c) => c.network?.rate_3gpp_caveat)" class="tw:flex tw:items-center tw:gap-1.5">
            <span class="an-tag an-tag--warn">≈</span>{{ t('analysis.bands.approx') }}
          </li>
        </ul>
      </section>

      <!-- charts -->
      <section class="tw:grid tw:grid-cols-1 tw:border-b tw:border-line tw:lg:grid-cols-3" :aria-label="t('analysis.charts.title')">
        <figure class="fig tw:m-0">
          <figcaption class="an-sect">{{ t('analysis.charts.cdfSinr') }}</figcaption>
          <Chart :option="sinrOption" height="250px" export-name="cdf-sinr" />
        </figure>
        <figure class="fig tw:m-0">
          <figcaption class="an-sect">{{ t('analysis.charts.cdfRate') }}</figcaption>
          <Chart :option="rateOption" height="250px" export-name="cdf-rate" />
        </figure>
        <figure class="fig tw:m-0">
          <figcaption class="an-sect">{{ t('analysis.charts.coverage') }}</figcaption>
          <Chart :option="coverageOption" height="250px" export-name="coverage-per-carrier" />
        </figure>
        <figure class="fig tw:m-0">
          <figcaption class="an-sect">{{ t('analysis.charts.rxMedian') }}</figcaption>
          <Chart :option="rxOption" height="230px" export-name="rx-median-per-carrier" />
        </figure>
        <figure class="fig tw:m-0">
          <figcaption class="an-sect">{{ t('analysis.charts.sinrMedian') }}</figcaption>
          <Chart :option="sinrBarOption" height="230px" export-name="sinr-median-per-carrier" />
        </figure>
        <p class="tw:col-span-full tw:px-4 tw:pb-2 tw:text-2xs" :class="cdfError ? 'tw:text-bad' : 'tw:text-ink-3'" role="status">
          {{ cdfError ? t('analysis.loadFailed', { message: cdfError }) : cdfLoading ? t('analysis.charts.loading') : t('analysis.notes.cdf') }}
        </p>
      </section>

      <RunNetworkSection :run-id="runId" :colors="colors" />

      <!-- by generation -->
      <section aria-labelledby="an-gens">
        <h2 id="an-gens" class="an-sect">{{ t('analysis.generations.title') }}</h2>
        <p v-if="!generations.length" class="tw:px-4 tw:pb-4 tw:text-xs tw:text-ink-3">{{ t('analysis.generations.none') }}</p>
        <div v-else class="tw:overflow-x-auto tw:pb-3">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('analysis.generations.generation') }}</th>
                <th class="an-num">{{ t('analysis.bands.coverage') }}</th>
                <th class="an-num">{{ t('analysis.bands.sinrMedian') }}</th>
                <th class="an-num">{{ t('analysis.bands.sinrP5') }}</th>
                <th class="an-num">{{ t('analysis.bands.rateMedian') }}</th>
                <th class="an-num">{{ t('analysis.bands.rateP5') }}</th>
                <th>{{ t('analysis.generations.servedShare') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="g in generations" :key="g.generation">
                <td class="tw:font-medium"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></td>
                <td class="an-num"><Qty :value="pct(g.coverage_fraction)" unit="%" /></td>
                <td class="an-num"><Qty :value="db(g.sinr_db_median)" unit="dB" /></td>
                <td class="an-num"><Qty :value="db(g.sinr_db_p5)" unit="dB" /></td>
                <td class="an-num"><Qty :value="mbps(g.rate_median_bps)" unit="Mbit/s" /></td>
                <td class="an-num"><Qty :value="mbps(g.rate_p5_bps)" unit="Mbit/s" /></td>
                <td>
                  <span v-for="(share, cid) in g.served_share_per_carrier ?? {}" :key="cid" class="tw:me-3 tw:inline-flex tw:gap-1">
                    <bdi dir="ltr" class="mono tw:text-2xs tw:text-ink-2">{{ cid }}</bdi><Qty :value="pct(share)" unit="%" />
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
          <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.generations.note') }}</p>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.fig {
  min-inline-size: 0;
}
.fig + .fig {
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
</style>
