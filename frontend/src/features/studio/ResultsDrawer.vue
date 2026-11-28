<script setup lang="ts">
import { useQueries } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobEvents, useListJobs } from '@/api/generated/jobs/jobs'
import type { Distribution, JobEventItem, RunCarrier } from '@/api/generated/model'
import { api } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { useStudioData } from '@/features/studio/data'
import { useStudioStore } from '@/features/studio/store'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const tab = ref<'metrics' | 'cdf' | 'generations' | 'log'>('metrics')

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const runCarriers = computed(() => d.run.data.value?.carriers.filter((c) => c.network) ?? [])
const color = (c: RunCarrier) => colors.value[c.preset ?? c.id] ?? '#888'
const ghz = (hz: number) => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
const pct = (v: number | null | undefined) => (v == null ? null : (v * 100).toFixed(1))
const mbps = (v: number | null | undefined) => (v == null ? null : (v / 1e6).toFixed(v >= 1e8 ? 0 : 1))
const db = (v: number | null | undefined) => (v == null ? null : v.toFixed(1))

// CDFs come from the backend (bns.app.results.cdf over outdoor cells); one request per carrier and metric
function distributions(metric: string) {
  return useQueries({
    queries: computed(() =>
      tab.value !== 'cdf'
        ? []
        : runCarriers.value.map((c) => ({
            queryKey: ['distribution', d.runId.value, c.id, metric],
            staleTime: Infinity,
            queryFn: ({ signal }: { signal: AbortSignal }) =>
              api.get<Distribution>(`/api/v1/runs/${encodeURIComponent(d.runId.value)}/distributions/${encodeURIComponent(c.id)}/${metric}`, undefined, signal),
          })),
    ),
  })
}
const sinr = distributions('sinr_db')
const rate = distributions('rate_bps')

function cdfOption(results: { data?: Distribution }[], scale: number, unit: string, log: boolean): ChartOption {
  return {
    grid: { left: 44, right: 14, top: 30, bottom: 34 },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 4, scale: true },
    yAxis: { type: 'value', min: 0, max: 1, name: 'F', splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
    series: results.flatMap((r, i) => {
      const c = runCarriers.value[i]
      if (!r.data || !c) return []
      return [{
        type: 'line' as const,
        name: `${ghz(c.frequency_hz)} GHz`,
        showSymbol: false,
        step: 'end' as const,
        lineStyle: { width: 1.6, color: color(c) },
        itemStyle: { color: color(c) },
        data: r.data.x.map((x, k) => [x * scale, r.data!.f[k]!]).filter(([x]) => Number.isFinite(x) && (!log || x! > 0)),
      }]
    }),
  }
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false))
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true))

const generations = computed(() => d.run.data.value?.generations ?? [])
// the newest job of this experiment (the job list is refreshed by the server's events) and its own record
const jobs = useListJobs({ limit: 20 })
const job = computed(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId))
const jobEvents = useListJobEvents(() => job.value?.job_id ?? '', { limit: 1000 }, { query: { enabled: computed(() => tab.value === 'log' && !!job.value) } })
const checkpoint = computed(() => job.value?.checkpoints.at(-1) ?? null)
type Attempt = { batch?: number; jobs?: number; attempt?: number; exit_code?: number; seconds?: number }
const attempts = computed(() => (job.value?.attempts ?? []) as Attempt[])
/** Windows exit codes of crashed workers are NTSTATUS values: shown in hexadecimal (0xC0000409) */
const exitCode = (c: number | undefined) => (c == null ? '–' : c > 255 ? `0x${c.toString(16).toUpperCase()}` : String(c))
function logLine(e: JobEventItem): string {
  const p = e.payload as { text?: string; from?: string | null; to?: string; reason?: string }
  if (e.type === 'state') return `── ${p.from ?? '·'} → ${p.to}${p.reason ? ` (${p.reason})` : ''}`
  return typeof p.text === 'string' ? p.text : `── ${e.type}`
}
const logText = computed(() => (jobEvents.data.value?.items ?? []).map(logLine).join('\n'))
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:shrink-0 tw:items-center tw:gap-3 tw:border-b tw:border-line tw:pe-2">
      <v-tabs v-model="tab">
        <v-tab value="metrics">{{ t('studio.results.metrics') }}</v-tab>
        <v-tab value="cdf">{{ t('studio.results.cdf') }}</v-tab>
        <v-tab value="generations">{{ t('studio.results.generations') }}</v-tab>
        <v-tab value="log">{{ t('studio.results.log') }}</v-tab>
      </v-tabs>
      <div class="tw:flex-1" />
      <ToolbarSelect
        v-if="d.experimentRuns.value.length"
        :model-value="d.runId.value"
        :options="d.experimentRuns.value.map((r) => ({ value: r.run_id, title: `${(r.created_utc ?? '').slice(0, 16).replace('T', ' ')} · ${r.profile ?? ''} · ${r.backend}`, subtitle: r.run_id, ltr: true }))"
        :label="t('studio.results.from')"
        mono
        max-width="24rem"
        @update:model-value="(v) => (studio.runId = v)"
      />
    </div>

    <p v-if="!d.runId.value" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.results.noRun') }}</p>

    <div v-else-if="tab === 'metrics'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <table class="metrics tw:w-full tw:text-xs">
        <thead class="tw:sticky tw:top-0 tw:bg-surface-variant">
          <tr class="tw:text-ink-2">
            <th class="tw:px-3 tw:py-1.5 tw:text-start tw:font-medium">{{ t('studio.carrier') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.coverage') }}</th>
            <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('studio.results.criterion') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.sinrMedian') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.sinrP5') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rxMedian') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rateMedian') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rateP5') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rate3gppP5') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.interferenceLimited') }}</th>
            <th class="tw:px-3 tw:text-start tw:font-medium">{{ t('studio.results.transmitting') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="c in runCarriers"
            :key="c.id"
            class="metrics__row tw:cursor-pointer"
            :class="{ 'metrics__row--on': studio.carrier === c.id }"
            tabindex="0"
            :aria-selected="studio.carrier === c.id"
            @click="studio.carrier = c.id"
            @keydown.enter.prevent="studio.carrier = c.id"
            @keydown.space.prevent="studio.carrier = c.id"
          >
            <td class="tw:px-3 tw:py-1.5">
              <span class="tw:flex tw:items-center tw:gap-2">
                <span class="tw:size-2.5 tw:rounded-sm" :style="{ background: color(c) }" />
                <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
                <span class="tw:text-ink-3"><Qty :value="(c.bandwidth_hz / 1e6).toFixed(0)" unit="MHz" /></span>
                <span v-if="c.generation === '6g' || c.status === 'candidate'" class="tw:rounded-sm tw:border tw:border-class-custom/40 tw:px-1 tw:text-2xs tw:text-class-custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
              </span>
            </td>
            <td class="tw:px-2 tw:text-end tw:font-semibold"><Qty :value="pct(c.network?.coverage_fraction)" unit="%" /></td>
            <td class="tw:px-2 tw:text-ink-3"><bdi dir="ltr" class="num">{{ c.network?.coverage_definition === 'snr_db' ? 'SINR' : c.network?.coverage_definition }} ≥ {{ c.network?.coverage_threshold }} dB</bdi></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="db(c.network?.sinr_db_median)" unit="dB" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="db(c.network?.sinr_db_p5)" unit="dB" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="db(c.network?.rx_power_dbm_median)" unit="dBm" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="mbps(c.network?.rate_median_bps)" unit="Mbit/s" /></td>
            <td class="tw:px-2 tw:text-end tw:font-semibold"><Qty :value="mbps(c.network?.rate_p5_bps)" unit="Mbit/s" /></td>
            <td class="tw:px-2 tw:text-end">
              <span v-if="c.network?.rate_3gpp_caveat" class="tw:me-1 tw:text-warn" :title="t('studio.results.approx')">≈</span>
              <Qty :value="mbps(c.network?.rate_3gpp_p5_bps)" unit="Mbit/s" />
            </td>
            <td class="tw:px-2 tw:text-end"><Qty :value="pct(c.network?.interference_limited_share)" unit="%" /></td>
            <td class="tw:px-3"><bdi dir="ltr" class="mono tw:text-2xs">{{ (c.network?.transmitting_stations ?? c.transmitting_sites).join(' ') }}</bdi></td>
          </tr>
        </tbody>
      </table>
      <div v-if="d.run.data.value" class="tw:flex tw:items-center tw:gap-2 tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">
        <ClassificationBadge :result="d.run.data.value.classification.result" :label="d.run.data.value.classification.label" />
        <span v-for="dev in d.run.data.value.classification.deviations.slice(0, 3)" :key="dev" class="tw:truncate" dir="ltr">{{ dev }}</span>
      </div>
    </div>

    <div v-else-if="tab === 'cdf'" class="tw:grid tw:min-h-0 tw:flex-1 tw:grid-cols-2 tw:gap-2 tw:p-2">
      <figure class="tw:flex tw:min-h-0 tw:flex-col">
        <figcaption class="tw:px-1 tw:text-2xs tw:text-ink-2">{{ t('studio.results.cdfSinr') }}</figcaption>
        <Chart :option="sinrOption" class="tw:flex-1" export-name="cdf-sinr" />
      </figure>
      <figure class="tw:flex tw:min-h-0 tw:flex-col">
        <figcaption class="tw:px-1 tw:text-2xs tw:text-ink-2">{{ t('studio.results.cdfRate') }}</figcaption>
        <p class="tw:px-1 tw:text-2xs tw:text-ink-3">{{ t('studio.results.logAxisNote') }}</p>
        <Chart :option="rateOption" class="tw:flex-1" export-name="cdf-rate" />
      </figure>
    </div>

    <div v-else-if="tab === 'generations'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <p v-if="!generations.length" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.results.noGenerations') }}</p>
      <table v-else class="metrics tw:w-full tw:text-xs">
        <thead class="tw:sticky tw:top-0 tw:bg-surface-variant tw:text-ink-2">
          <tr>
            <th class="tw:px-3 tw:py-1.5 tw:text-start tw:font-medium">{{ t('studio.results.generation') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.coverage') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.sinrMedian') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rateP5') }}</th>
            <th class="tw:px-3 tw:text-start tw:font-medium">{{ t('studio.results.servingShare') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="g in generations" :key="g.generation" class="metrics__row">
            <td class="tw:px-3 tw:py-1.5 tw:font-medium"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="pct(g.coverage_fraction)" unit="%" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="db(g.sinr_db_median)" unit="dB" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="mbps(g.rate_p5_bps)" unit="Mbit/s" /></td>
            <td class="tw:px-3">
              <span v-for="(share, cid) in g.served_share_per_carrier" :key="cid" class="tw:me-3"><bdi dir="ltr" class="mono tw:text-2xs">{{ cid }}</bdi> <Qty :value="pct(share as number)" unit="%" /></span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-2" data-testid="run-log">
      <p v-if="!job" class="tw:p-2 tw:text-xs tw:text-ink-3">{{ t('job.none') }}</p>
      <template v-else>
        <div class="tw:mb-1 tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1 tw:px-1 tw:text-2xs tw:text-ink-2">
          <span class="tw:font-semibold" :class="{ 'tw:text-ok': job.state === 'completed', 'tw:text-bad': job.state === 'failed' || job.state === 'interrupted', 'tw:text-accent': job.state === 'running' || job.state === 'cancelling' }">{{ t(`job.${job.state}`) }}</span>
          <span class="num">{{ t('job.traces', { done: job.done, total: job.total }) }}</span>
          <span v-if="job.evaluating">{{ t('job.evaluating') }}</span>
          <span v-if="job.retries" class="num">{{ t('job.retries', { n: job.retries }) }}</span>
          <span v-if="checkpoint" class="num">{{ t('job.checkpoint', { cached: checkpoint.cached, toTrace: checkpoint.to_trace, committed: checkpoint.traces_committed }) }}</span>
          <span v-if="job.resumed_from" class="tw:text-ink-3">{{ t('job.resumedFrom', { id: job.resumed_from.slice(-12) }) }}</span>
          <span v-if="job.output_run" class="tw:truncate tw:text-ink-3">{{ t('job.output') }}: <bdi dir="ltr" class="mono">{{ job.output_run }}</bdi></span>
          <bdi dir="ltr" class="mono tw:text-ink-3">{{ job.job_id }}</bdi>
        </div>
        <p v-if="job.error" class="tw:px-1 tw:pb-1 tw:text-2xs tw:text-bad" dir="ltr">{{ job.error }}</p>
        <table v-if="attempts.length" class="metrics tw:mb-2 tw:text-2xs">
          <thead class="tw:text-ink-2">
            <tr>
              <th class="tw:px-2 tw:py-1 tw:text-start tw:font-medium">{{ t('job.attempts') }}</th>
              <th class="tw:px-2 tw:text-end tw:font-medium"><bdi dir="ltr">batch</bdi></th>
              <th class="tw:px-2 tw:text-end tw:font-medium"><bdi dir="ltr">jobs</bdi></th>
              <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('job.exitCode') }}</th>
              <th class="tw:px-2 tw:text-end tw:font-medium"><bdi dir="ltr">s</bdi></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(a, i) in attempts" :key="i">
              <td class="tw:px-2 tw:py-0.5">{{ t('job.attempt', { n: a.attempt ?? i + 1 }) }}</td>
              <td class="num tw:px-2 tw:text-end">{{ a.batch ?? '–' }}</td>
              <td class="num tw:px-2 tw:text-end">{{ a.jobs ?? '–' }}</td>
              <td class="tw:px-2 tw:text-end" :class="a.exit_code === 0 ? 'tw:text-ok' : 'tw:text-bad'"><bdi dir="ltr" class="mono">{{ exitCode(a.exit_code) }}</bdi><span v-if="a.exit_code === 0"> · {{ t('job.committedNote') }}</span></td>
              <td class="num tw:px-2 tw:text-end">{{ a.seconds ?? '–' }}</td>
            </tr>
          </tbody>
        </table>
        <pre class="log mono tw:overflow-auto tw:rounded-control tw:bg-surface-sunken tw:p-2 tw:text-2xs" dir="ltr" :aria-label="t('job.log')">{{ logText || job.log_tail.join('\n') }}</pre>
      </template>
    </div>
  </div>
</template>

<style scoped>
.metrics td,
.metrics th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
}
.metrics__row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.metrics__row--on {
  background: rgb(var(--v-theme-primary) / 0.08);
}
.log {
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
}
</style>
