<script setup lang="ts">
/**
 * Comparison › one run (the Folio page's body): the facts the result must be read with, the chosen carrier's key
 * figures first (coverage with its criterion, SINR p5 / median, Shannon rate p5 / median, the 3GPP-mapped p5 with its
 * caveat), every carrier of the saved network run in one table (a row chooses the carrier), the distributions the
 * backend computes over the outdoor cells (CDF of SINR with the −40 dB floor, CDF of the Shannon rate on a logarithmic
 * axis), coverage, median received power and median SINR per carrier, the network against each site alone, and the
 * by-generation summary of mixed networks. Nothing is recomputed here.
 */
import { useQueries } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { ComparisonCdf, RunCarrier } from '@/api/generated/model'
import { useGetRun } from '@/api/generated/runs/runs'
import { api } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { tooltip } from '@/features/analysis/chart'
import { cdfPoints } from '@/features/analysis/compare'
import RunContext from '@/features/analysis/RunContext.vue'
import RunNetworkSection from '@/features/analysis/RunNetworkSection.vue'
import { criterion } from '@/features/analysis/runs'
import { db, errorMessage, ghz, mbps, mhz, pct } from '@/lib/format'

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
const minus = (v: string | null) => (v == null ? '—' : v.replace('-', '−'))

// the carrier whose key figures lead the page (a row of the table chooses it)
const focusId = ref<string | null>(null)
watch(
  network,
  (n) => {
    if (!n.some((c) => c.id === focusId.value)) focusId.value = n[0]?.id ?? null
  },
  { immediate: true },
)
const focus = computed(() => network.value.find((c) => c.id === focusId.value) ?? null)
const net = computed(() => focus.value?.network ?? null)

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
const rule = (results: { data?: ComparisonCdf }[]) => results.find((r) => r.data)?.data?.rule ?? null
/** per carrier: how many outdoor cells the core put at the floor (SINR) or left out (zero rates) */
function counts(results: { data?: ComparisonCdf }[], metric: 'sinr' | 'rate') {
  return results.flatMap((r, i) => {
    const c = network.value[i]
    if (!r.data || !c) return []
    const n = metric === 'sinr' ? r.data.floored : r.data.dropped
    return [{ id: c.id, label: label(c), n, of: r.data.outdoor_cells }]
  })
}

const c = computed(() => theme.current.value.colors as Record<string, string>)
function cdfOption(results: { data?: ComparisonCdf }[], scale: number, unit: string, log: boolean): ChartOption {
  return {
    grid: { left: 44, right: 16, top: network.value.length > 3 ? 52 : 36, bottom: 32 },
    legend: { type: 'scroll' },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 6, scale: true },
    yAxis: { type: 'value', name: 'F', min: 0, max: 1, splitNumber: 4 },
    tooltip: tooltip(c.value, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? v.toFixed(3) : String(v)) }),
    series: results.flatMap((r, i) => {
      const carrier = network.value[i]
      if (!r.data || !carrier) return []
      return [
        {
          type: 'line' as const,
          name: label(carrier),
          showSymbol: false,
          step: 'end' as const,
          lineStyle: { width: carrier.id === focusId.value ? 2.5 : 1.75, color: color(carrier), type: carrier.custom ? ('dashed' as const) : ('solid' as const) },
          itemStyle: { color: color(carrier) },
          data: cdfPoints(r.data, scale, log),
        },
      ]
    }),
  }
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false))
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true))
const categories = computed(() => network.value.map((x) => ghz(x.frequency_hz)))

// coverage is a share of the whole: bars from zero; medians in dB and dBm are positions, drawn as dots (no truncated bars)
const coverageOption = computed<ChartOption>(() => ({
  grid: { left: 44, right: 16, top: 36, bottom: 32 },
  legend: { show: false },
  xAxis: { type: 'category', name: 'GHz', nameGap: 6, data: categories.value, axisTick: { show: false } },
  yAxis: { type: 'value', min: 0, max: 100, name: '%', splitNumber: 4 },
  tooltip: tooltip(c.value, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) }),
  series: [
    {
      type: 'bar' as const,
      name: t('analysis.bands.coverage'),
      barMaxWidth: 28,
      itemStyle: { borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top' as const, fontSize: 11, formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? p.value.toFixed(1) : ''), color: c.value['ink-2'] },
      data: network.value.map((x) => ({
        value: Number(pct(x.network?.coverage_fraction) ?? Number.NaN),
        itemStyle: x.custom ? { color: color(x), opacity: 0.55, borderColor: color(x), borderType: 'dashed' as const, borderWidth: 1 } : { color: color(x) },
      })),
    },
  ],
}))
function dotOption(values: (number | null)[], unit: string, digits: number): ChartOption {
  return {
    grid: { left: 48, right: 16, top: 36, bottom: 32 },
    legend: { show: false },
    xAxis: { type: 'category', name: 'GHz', nameGap: 6, data: categories.value, axisTick: { show: false } },
    yAxis: { type: 'value', name: unit, splitNumber: 4, scale: true },
    tooltip: tooltip(c.value, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(digits)} ${unit}` : String(v)) }),
    series: [
      {
        type: 'scatter' as const,
        symbolSize: 11,
        label: { show: true, position: 'top' as const, fontSize: 11, distance: 8, formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? p.value.toFixed(digits).replace('-', '−') : ''), color: c.value['ink-2'] },
        data: network.value.map((x, i) => ({ value: values[i] ?? Number.NaN, itemStyle: { color: color(x), opacity: x.custom ? 0.6 : 1, borderColor: c.value.surface, borderWidth: 1.5 } })),
      },
    ],
  }
}
const rxOption = computed(() => dotOption(network.value.map((x) => x.network?.rx_power_dbm_median ?? null), 'dBm', 1))
const sinrDotOption = computed(() => dotOption(network.value.map((x) => x.network?.sinr_db_median ?? null), 'dB', 1))

const generations = computed(() => run.data.value?.generations ?? [])
const errorText = computed(() => (run.error.value ? errorMessage(run.error.value, t('common.offline')) : null))
</script>

<template>
  <div class="cg">
    <StateBlock v-if="!runId" kind="empty" :title="t('analysis.single.none')" :text="t('analysis.noRuns')" />
    <StateBlock v-else-if="errorText" kind="error" :title="t('analysis.state.runFailed')" :text="errorText">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="run.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <StateBlock v-else-if="!run.data.value" kind="loading" :title="t('analysis.state.runLoading')" />

    <template v-else>
      <RunContext :run="run.data.value" />

      <!-- the chosen carrier: key figures first -->
      <AnSection id="an-bands" :title="t('analysis.bands.title')">
        <div v-if="focus && net" class="cg__lead" data-testid="an-key-figures" :data-carrier="focus.id">
          <div class="cg__carrier">
            <span class="cg__sw" :class="{ 'cg__sw--custom': focus.custom }" :style="{ '--sw': color(focus) }" aria-hidden="true" />
            <span class="cg__cname">{{ focus.label ?? focus.id }}</span>
            <bdi dir="ltr" class="cg__cq">{{ ghz(focus.frequency_hz) }} GHz · {{ mhz(focus.bandwidth_hz) }} MHz</bdi>
            <span v-if="focus.custom" class="at-tag at-tag--custom">{{ t('analysis.bands.custom') }}</span>
            <span v-if="statusKey(focus.status)" class="cg__status">{{ t(`analysis.status.${statusKey(focus.status)}`) }}</span>
          </div>
          <div class="cg__figures">
            <KeyFigure :label="t('analysis.bands.coverage')" :value="pct(net.coverage_fraction)" unit="%" :note="criterion(net)" />
            <KeyFigure :label="t('analysis.bands.sinrP5')" :value="db(net.sinr_db_p5)" unit="dB" />
            <KeyFigure :label="t('analysis.bands.sinrMedian')" :value="db(net.sinr_db_median)" unit="dB" />
            <KeyFigure :label="t('analysis.bands.rateP5')" :value="mbps(net.rate_p5_bps)" unit="Mbit/s" />
            <KeyFigure :label="t('analysis.bands.rateMedian')" :value="mbps(net.rate_median_bps)" unit="Mbit/s" />
            <KeyFigure
              :label="t('analysis.bands.rate3gppP5')"
              :value="mbps(net.rate_3gpp_p5_bps)"
              unit="Mbit/s"
              size="md"
              :approx="!!net.rate_3gpp_caveat"
              :approx-title="t('analysis.bands.approx')"
              :note="net.rate_3gpp_caveat ? t('analysis.bands.approxShort') : null"
            />
          </div>
          <p v-if="net.rate_3gpp_model" class="at-note">{{ t('analysis.bands.mapping') }} <bdi dir="ltr" lang="en">{{ net.rate_3gpp_model }}</bdi></p>
        </div>
        <div class="cg__scroll">
          <table class="at-table at-table--compact cg__table">
            <caption class="tw:sr-only">{{ t('analysis.bands.caption') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.bands.carrier') }}</th>
                <th scope="col" class="num">{{ t('analysis.bands.bandwidth') }} <span class="cg__unit">MHz</span></th>
                <th scope="col">{{ t('analysis.bands.status') }}</th>
                <th scope="col" class="num">{{ t('analysis.bands.coverage') }} <span class="cg__unit">%</span></th>
                <th scope="col">{{ t('analysis.bands.criterion') }}</th>
                <th scope="col" class="num">{{ t('analysis.bands.sinrMedian') }} <span class="cg__unit">dB</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.sinrP5') }} <span class="cg__unit">dB</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rxMedian') }} <span class="cg__unit">dBm</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rateMedian') }} <span class="cg__unit">Mbit/s</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rateP5') }} <span class="cg__unit">Mbit/s</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rate3gppP5') }} <span class="cg__unit">Mbit/s</span></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="x in carriers"
                :key="x.id"
                :tabindex="x.network ? 0 : undefined"
                :aria-selected="x.network ? x.id === focusId : undefined"
                :data-carrier="x.id"
                @click="x.network && (focusId = x.id)"
                @keydown.enter.prevent="x.network && (focusId = x.id)"
                @keydown.space.prevent="x.network && (focusId = x.id)"
              >
                <td>
                  <span class="cg__cell-carrier">
                    <span class="cg__sw" :class="{ 'cg__sw--custom': x.custom }" :style="{ '--sw': color(x) }" aria-hidden="true" />
                    <bdi dir="ltr" class="num cg__strong">{{ ghz(x.frequency_hz) }} GHz</bdi>
                    <bdi dir="ltr" class="cg__label">{{ x.label ?? x.id }}</bdi>
                    <span v-if="x.custom" class="at-tag at-tag--custom">{{ t('analysis.bands.custom') }}</span>
                  </span>
                </td>
                <td class="num">{{ mhz(x.bandwidth_hz) }}</td>
                <td class="cg__quiet">{{ statusKey(x.status) ? t(`analysis.status.${statusKey(x.status)}`) : (x.status ?? '—') }}</td>
                <template v-if="x.network">
                  <td class="num cg__strong">{{ pct(x.network.coverage_fraction) ?? '—' }}</td>
                  <td class="cg__quiet"><bdi dir="ltr" class="num">{{ criterion(x.network) ?? '—' }}</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ minus(db(x.network.sinr_db_median)) }}</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ minus(db(x.network.sinr_db_p5)) }}</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ minus(db(x.network.rx_power_dbm_median)) }}</bdi></td>
                  <td class="num">{{ mbps(x.network.rate_median_bps) ?? '—' }}</td>
                  <td class="num cg__strong">{{ mbps(x.network.rate_p5_bps) ?? '—' }}</td>
                  <td class="num">
                    <span class="cg__approx" :title="x.network.rate_3gpp_model ?? ''">
                      <span v-if="x.network.rate_3gpp_caveat" class="at-tag at-tag--warn" :title="t('analysis.bands.approx')">≈</span>
                      {{ mbps(x.network.rate_3gpp_p5_bps) ?? '—' }}
                    </span>
                  </td>
                </template>
                <td v-else colspan="8" class="cg__quiet">{{ t('analysis.bands.noNetwork') }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <template #notes>
          <p v-if="hasCandidate6g">{{ t('analysis.notes.candidate6g') }}</p>
          <p>{{ t('analysis.notes.shannon') }}</p>
          <p v-if="network.some((x) => x.network?.rate_3gpp_caveat)" class="cg__note-approx"><span class="at-tag at-tag--warn">≈</span>{{ t('analysis.bands.approx') }}</p>
        </template>
      </AnSection>

      <!-- distributions over the outdoor cells -->
      <AnSection id="an-cdf" :title="t('analysis.charts.distributions')">
        <StateBlock v-if="cdfError" kind="error" :title="t('analysis.charts.failed')" :text="cdfError" compact />
        <StateBlock v-else-if="cdfLoading" kind="loading" :title="t('analysis.charts.loading')" compact plain />
        <div v-else class="cg__pair">
          <figure class="cg__fig">
            <figcaption class="cg__cap">{{ t('analysis.charts.cdfSinr') }}</figcaption>
            <Chart :option="sinrOption" height="260px" export-name="cdf-sinr" :label="t('analysis.charts.cdfSinr')" />
            <p v-if="rule(sinr)" class="at-note"><bdi dir="ltr" lang="en">{{ rule(sinr) }}</bdi></p>
            <p v-for="n in counts(sinr, 'sinr')" :key="n.id" class="at-note">
              <bdi dir="ltr" class="num">{{ n.label }}</bdi>: {{ t('analysis.charts.floored', { n: n.n, of: n.of }) }}
            </p>
          </figure>
          <figure class="cg__fig">
            <figcaption class="cg__cap">{{ t('analysis.charts.cdfRate') }} <span class="cg__axis">{{ t('analysis.charts.logAxis') }}</span></figcaption>
            <Chart :option="rateOption" height="260px" export-name="cdf-rate" :label="t('analysis.charts.cdfRate')" />
            <p v-if="rule(rate)" class="at-note"><bdi dir="ltr" lang="en">{{ rule(rate) }}</bdi></p>
            <p v-for="n in counts(rate, 'rate')" :key="n.id" class="at-note">
              <bdi dir="ltr" class="num">{{ n.label }}</bdi>: {{ t('analysis.charts.dropped', { n: n.n, of: n.of }) }}
            </p>
          </figure>
        </div>
        <template #notes><p>{{ t('analysis.notes.cdf') }}</p></template>
      </AnSection>

      <!-- per carrier -->
      <AnSection id="an-per-carrier" :title="t('analysis.charts.perCarrier')">
        <div class="cg__three">
          <figure class="cg__fig">
            <figcaption class="cg__cap">{{ t('analysis.charts.coverage') }}</figcaption>
            <Chart :option="coverageOption" height="230px" export-name="coverage-per-carrier" :label="t('analysis.charts.coverage')" />
          </figure>
          <figure class="cg__fig">
            <figcaption class="cg__cap">{{ t('analysis.charts.rxMedian') }}</figcaption>
            <Chart :option="rxOption" height="230px" export-name="rx-median-per-carrier" :label="t('analysis.charts.rxMedian')" />
          </figure>
          <figure class="cg__fig">
            <figcaption class="cg__cap">{{ t('analysis.charts.sinrMedian') }}</figcaption>
            <Chart :option="sinrDotOption" height="230px" export-name="sinr-median-per-carrier" :label="t('analysis.charts.sinrMedian')" />
          </figure>
        </div>
        <template #notes><p>{{ t('analysis.charts.dotNote') }}</p></template>
      </AnSection>

      <RunNetworkSection :run-id="runId" :colors="colors" />

      <!-- by generation -->
      <AnSection id="an-gens" :title="t('analysis.generations.title')">
        <StateBlock v-if="!generations.length" kind="empty" :title="t('analysis.generations.noneTitle')" :text="t('analysis.generations.none')" compact plain />
        <div v-else class="cg__scroll">
          <table class="at-table at-table--compact">
            <caption class="tw:sr-only">{{ t('analysis.generations.title') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.generations.generation') }}</th>
                <th scope="col" class="num">{{ t('analysis.bands.coverage') }} <span class="cg__unit">%</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.sinrMedian') }} <span class="cg__unit">dB</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.sinrP5') }} <span class="cg__unit">dB</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rateMedian') }} <span class="cg__unit">Mbit/s</span></th>
                <th scope="col" class="num">{{ t('analysis.bands.rateP5') }} <span class="cg__unit">Mbit/s</span></th>
                <th scope="col">{{ t('analysis.generations.servedShare') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="g in generations" :key="g.generation">
                <th scope="row" class="cg__rowhead"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></th>
                <td class="num cg__strong">{{ pct(g.coverage_fraction) ?? '—' }}</td>
                <td class="num"><bdi dir="ltr">{{ minus(db(g.sinr_db_median)) }}</bdi></td>
                <td class="num"><bdi dir="ltr">{{ minus(db(g.sinr_db_p5)) }}</bdi></td>
                <td class="num">{{ mbps(g.rate_median_bps) ?? '—' }}</td>
                <td class="num">{{ mbps(g.rate_p5_bps) ?? '—' }}</td>
                <td>
                  <span v-for="(share, cid) in g.served_share_per_carrier ?? {}" :key="cid" class="cg__share">
                    <bdi dir="ltr">{{ cid }} <span class="num">{{ pct(share) }} %</span></bdi>
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <template v-if="generations.length" #notes><p>{{ t('analysis.generations.note') }}</p></template>
      </AnSection>
    </template>
  </div>
</template>

<style scoped>
.cg {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  font-size: 0.8125rem;
}
.cg__lead {
  display: grid;
  gap: 10px;
  padding: 14px 16px 16px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.cg__carrier {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}
.cg__cname {
  font-size: 0.9375rem;
  font-weight: 600;
}
.cg__cq {
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.cg__status {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.cg__figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(132px, 1fr));
  gap: 14px 20px;
}
.cg__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 50%;
  background: var(--sw);
}
.cg__sw--custom {
  background: transparent;
  box-shadow: inset 0 0 0 2px var(--sw);
}
.cg__scroll {
  overflow-x: auto;
}
.cg__table th {
  white-space: normal;
  min-inline-size: 64px;
  vertical-align: bottom;
}
.cg__table td {
  white-space: nowrap;
}
.cg__unit {
  font-weight: 500;
  white-space: nowrap;
}
.cg__cell-carrier {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.cg__label {
  overflow: hidden;
  max-inline-size: 13rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.cg__strong {
  font-weight: 600;
}
.cg__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.cg__approx {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.cg__note-approx {
  display: flex;
  align-items: center;
  gap: 6px;
}
.cg__pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 16px 24px;
}
.cg__three {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px 24px;
}
.cg__fig {
  display: grid;
  gap: 4px;
  min-inline-size: 0;
  margin: 0;
}
.cg__cap {
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.cg__axis {
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
.cg__rowhead {
  position: static;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: transparent;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.cg__share {
  display: inline-block;
  margin-inline-end: 12px;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink-2));
}
</style>
