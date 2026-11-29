<script setup lang="ts">
/**
 * Results of the working design (evaluated by the backend from the path-gain cache, or a saved run's recorded
 * arrays of exactly this design) or of a saved run chosen here; the experiment's newest job and its log. Every
 * number is the backend's; the drawer only lays them out.
 */
import { useQueries } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobEvents, useListJobs } from '@/api/generated/jobs/jobs'
import type { Distribution, JobEventItem, NetworkSummary } from '@/api/generated/model'
import { api } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import AutoPlan from '@/features/planning/AutoPlan.vue'
import LosProfile from '@/features/planning/LosProfile.vue'
import { applyKeptPlan } from '@/features/planning/data'
import type { KeptPlan } from '@/features/planning/reevaluate'
import { useStudioData } from '@/features/studio/data'
import { missingFromGeneration, useDesign } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import { db, ghz, mbps, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const tab = ref<'metrics' | 'cdf' | 'generations' | 'autoplan' | 'profile' | 'log'>('metrics')

// the line-of-sight profile (A11): opened from the station inspector, the point picked on the map; the shown carrier's
// frequency and the design's receiver height (the profile is geometry only: flat ground, current building heights)
watch(
  () => studio.profile?.stationId ?? null,
  (id) => {
    if (!id) return
    tab.value = 'profile'
    const p = ui.panel('studio', 'bottom')
    p.collapsed = false
  },
)
// automatic planning asked for from another screen (Network Planning › Plan in the Studio): its tab, drawer open
watch(
  () => studio.request,
  (r) => {
    if (r !== 'autoplan') return
    studio.request = null
    tab.value = 'autoplan'
    ui.panel('studio', 'bottom').collapsed = false
  },
  { immediate: true },
)
const profileStation = computed(() => {
  const s = studio.stations.find((x) => x.station_id === studio.profile?.stationId)
  return s ? { station_id: s.station_id, x: s.x, y: s.y, antenna_height_m: s.antenna_height_m } : null
})
const profileFrequency = computed(() => d.carriers.value.find((c) => c.id === studio.carrier)?.frequency_hz ?? null)
const profileSynthetic = computed(() => (design.validation.value?.dataset?.synthetic_percent ?? 0) > 0)
/** automatic planning from the cache (bns.app.planning): the kept plan's patch (the planned carrier's on/off only) is
 * applied by the core to the design AS IT IS NOW, then stored as one undoable edit; if the design changed while the
 * request was out, it is applied again to the newer design, so no edit made meanwhile is lost */
const planNote = ref<string | null>(null)
async function keepPlan(plan: KeptPlan): Promise<void> {
  planNote.value = null
  for (let attempt = 0; attempt < 3; attempt++) {
    const sent = studio.config
    if (!sent) return
    const sentKey = JSON.stringify(sent)
    try {
      const applied = await applyKeptPlan(sent as unknown as Record<string, unknown>, plan.patch)
      if (!studio.config || JSON.stringify(studio.config) !== sentKey) continue // edited meanwhile: apply again
      studio.edit((draft) => {
        draft.stations = applied.stations as never
      })
      return
    } catch (e) {
      planNote.value = e instanceof Error ? e.message : String(e)
      return
    }
  }
  planNote.value = t('studio.results.planBusy')
}

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)

interface Row {
  id: string
  frequency_hz: number
  bandwidth_hz: number
  color: string
  candidate: boolean
  network: (NetworkSummary & { coverage_definition?: string | null; coverage_threshold?: number | null }) | null
  transmitting: string[]
  state: string
  missing?: number
}

/** candidate 6G carriers of the design (bns.app.design_actions.is_candidate_6g, from the validation) */
const candidate6g = computed(() => new Set((design.validation.value?.carriers ?? []).filter((c) => c.candidate_6g).map((c) => c.carrier_id)))

/** the design's carriers: the shown one's evaluation and the other selected carriers' states (from /evaluate) */
const designRows = computed<Row[]>(() => {
  const e = design.shown.value
  const others = (design.current.value?.other_carriers ?? {}) as Record<string, { state: string; summary?: NetworkSummary; missing?: number }>
  return studio.selectedCarriers.map((c) => {
    const own = e && e.carrier === c.id ? (e.summary as NetworkSummary) : (others[c.id]?.summary ?? null)
    const tr = design.traces.value?.carriers.find((x) => x.carrier_id === c.id)
    const state = e && e.carrier === c.id ? (design.current.value ? 'current' : 'stale') : (others[c.id]?.state ?? (tr && !tr.transmitting ? 'no_transmitter' : 'traces_missing'))
    return {
      id: c.id,
      frequency_hz: c.frequency_hz,
      bandwidth_hz: c.bandwidth_hz,
      color: colors.value[c.preset] ?? '#888',
      candidate: candidate6g.value.has(c.id),
      network: own,
      transmitting: (own?.transmitting_stations as string[] | undefined) ?? tr?.stations ?? [],
      state,
      missing: tr?.missing,
    }
  })
})
const runRows = computed<Row[]>(() =>
  (d.run.data.value?.carriers ?? []).filter((c) => c.network).map((c) => ({
    id: c.id,
    frequency_hz: c.frequency_hz,
    bandwidth_hz: c.bandwidth_hz,
    color: colors.value[c.preset ?? c.id] ?? '#888',
    candidate: c.generation === '6g' || c.status === 'candidate',
    network: c.network,
    transmitting: c.network?.transmitting_stations ?? c.transmitting_sites,
    state: 'current',
  })),
)
const rows = computed(() => (studio.view === 'run' ? runRows.value : designRows.value))
const stateText = (r: Row) => (r.state === 'current' ? '' : r.state === 'stale' ? t('studio.results.stale') : r.state === 'no_transmitter' ? t('studio.result.noTransmitter') : t('studio.result.notSimulated', { n: r.missing ?? '?' }))

// CDFs over outdoor cells (bns.app.results.cdf): of a saved run's recorded arrays, or of the design's current evaluations
// (the same function through GET /experiments/evaluations/{id}/distributions/{metric})
interface CdfRow {
  id: string
  frequency_hz: number
  color: string
  url: string
}
const designCdfRows = computed<CdfRow[]>(() => {
  const e = design.current.value
  if (!e) return []
  const others = (e.other_carriers ?? {}) as Record<string, { state: string; evaluation_id?: string }>
  return studio.selectedCarriers.flatMap((c) => {
    const id = c.id === e.carrier ? e.evaluation_id : others[c.id]?.state === 'current' ? others[c.id]?.evaluation_id : null
    return id ? [{ id: c.id, frequency_hz: c.frequency_hz, color: colors.value[c.preset] ?? '#888', url: `/api/v1/experiments/evaluations/${encodeURIComponent(id)}/distributions` }] : []
  })
})
const cdfRows = computed<CdfRow[]>(() =>
  studio.view === 'run'
    ? runRows.value.map((c) => ({ id: c.id, frequency_hz: c.frequency_hz, color: c.color, url: `/api/v1/runs/${encodeURIComponent(d.runId.value)}/distributions/${encodeURIComponent(c.id)}` }))
    : designCdfRows.value,
)
function distributions(metric: string) {
  return useQueries({
    queries: computed(() =>
      tab.value !== 'cdf'
        ? []
        : cdfRows.value.map((c) => ({
            queryKey: ['distribution', c.url, metric],
            staleTime: Infinity,
            retry: false,
            queryFn: ({ signal }: { signal: AbortSignal }) => api.get<Distribution>(`${c.url}/${metric}`, undefined, signal),
          })),
    ),
  })
}
const sinr = distributions('sinr_db')
const rate = distributions('rate_bps')
function cdfOption(results: { data?: Distribution }[], scale: number, unit: string, log: boolean, share: string): ChartOption {
  return {
    grid: { left: 44, right: 14, top: 30, bottom: 34 },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 4, scale: true },
    yAxis: { type: 'value', min: 0, max: 1, name: `F · ${share}`, nameTextStyle: { align: 'left' }, splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
    series: results.flatMap((r, i) => {
      const c = cdfRows.value[i]
      if (!r.data || !c) return []
      return [{ type: 'line' as const, name: `${ghz(c.frequency_hz)} GHz`, showSymbol: false, step: 'end' as const, lineStyle: { width: 1.6, color: c.color }, itemStyle: { color: c.color }, data: r.data.x.map((x, k) => [x * scale, r.data!.f[k]!]) }]
    }),
  }
}
/** what F is the share of (every outdoor cell, or those with a value), from the answers (bns comparison_cdf) */
function shareLabel(results: { data?: Distribution }[]): string {
  const all = results.every((r) => !r.data || r.data.share_of === 'outdoor')
  return all ? t('studio.cdf.shareOutdoor') : t('studio.cdf.shareWithValue')
}
/** per carrier: the rule, and the cells floored or left out (never silently) */
function cdfNotes(results: { data?: Distribution }[]): { id: string; text: string }[] {
  return results.flatMap((r, i) => {
    const c = cdfRows.value[i]
    const dd = r.data
    if (!c || !dd) return []
    const parts = [t('studio.cdf.cells', { n: dd.denominator, outdoor: dd.outdoor_cells })]
    if (dd.floored) parts.push(t('studio.cdf.floored', { n: dd.floored }))
    if (dd.dropped) parts.push(t('studio.cdf.dropped', { n: dd.dropped }))
    if (!dd.floored && dd.non_finite_cells) parts.push(t('studio.cdf.withoutValue', { n: dd.non_finite_cells }))
    return [{ id: c.id, text: `${ghz(c.frequency_hz)} GHz: ${parts.join(' · ')}` }]
  })
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false, shareLabel(sinr.value)))
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true, shareLabel(rate.value)))
const sinrRule = computed(() => sinr.value.find((r) => r.data)?.data?.rule ?? '')
const rateRule = computed(() => rate.value.find((r) => r.data)?.data?.rule ?? '')

/** every carrier of the shown result with its generation: a generation's figures cover only those with results */
const carrierGenerations = computed(() =>
  studio.view === 'run'
    ? (d.run.data.value?.carriers ?? []).map((c) => ({ id: c.id, generation: c.generation ?? '' }))
    : (design.validation.value?.carriers ?? []).map((c) => ({ id: c.carrier_id, generation: c.generation })),
)
const generations = computed(() => {
  const rows =
    studio.view === 'run'
      ? (d.run.data.value?.generations ?? []).map((g) => ({ generation: g.generation, carriers: g.carriers, coverage: g.coverage_fraction, sinr: g.sinr_db_median, rate: g.rate_p5_bps, shares: g.served_share_per_carrier ?? {}, by: 'carrier' as const }))
      : (design.shown.value?.generations ?? []).map((g) => {
          const s = g.summary as { coverage_fraction?: number; sinr_db_median?: number; rate_p5_bps?: number }
          return { generation: g.generation, carriers: g.carriers, coverage: s.coverage_fraction, sinr: s.sinr_db_median, rate: s.rate_p5_bps, shares: g.served_share_per_station ?? {}, by: 'station' as const }
        })
  return rows.map((g) => ({ ...g, missing: missingFromGeneration(g.generation, g.carriers, carrierGenerations.value) }))
})
/** the shown carrier's other figures (all recorded or computed by bns; nothing derived here) */
type Summary = NetworkSummary & { sectors?: number; served_share_per_site?: number[] | null }
const shownRow = computed(() => rows.value.find((r) => r.id === studio.carrier) ?? null)
const details = computed(() => {
  const n = shownRow.value?.network as Summary | null | undefined
  if (!n) return null
  const ev = studio.view === 'design' ? design.shown.value : null
  const ids = ev?.station_ids ?? []
  const shares = (n.served_share_per_site ?? []).map((v, i) => ({ id: ids[i] ?? `#${i + 1}`, v })).filter((x) => x.v > 0)
  return {
    rxP5: n.rx_power_dbm_p5,
    noise: n.noise_dbm,
    unreached: n.unreached_fraction,
    sectors: n.sectors ?? null,
    traceSeconds: ev ? ev.trace_seconds : null,
    runTraceSeconds: studio.view === 'run' ? ((d.run.data.value?.timing as { trace_wall_seconds?: number } | null)?.trace_wall_seconds ?? null) : null,
    shares: ev ? shares : [],
    others: ((n.other_carriers ?? []) as { carrier: string; overlap: number; stations: string[] }[]),
  }
})
const carrierName = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${ghz(c.frequency_hz)} GHz / ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
}
/** every deviation of the shown classification, worded by bns (design) or as the run recorded it */
const deviations = computed(() => {
  if (studio.view === 'design') {
    const texts = (design.shown.value?.deviation_texts ?? design.validation.value?.deviation_texts ?? []) as { text: string; ar: string; en: string }[]
    return texts.map((x) => ({ text: ui.lang === 'ar' ? x.ar : x.en, recorded: false }))
  }
  return (classification.value?.deviations ?? []).map((x) => ({ text: x, recorded: true }))
})
/** the scientific limitations of a run of this design (bns: experiment.limitation_items), in the interface language */
const limitations = computed(() => (studio.view === 'design' ? (design.validation.value?.limitations ?? []).map((l) => (ui.lang === 'ar' ? l.ar : l.en)) : []))

/** the design's generation figures belong to the configuration before the last edit until it is evaluated again */
const generationsStale = computed(() => studio.view === 'design' && !design.current.value && !!design.shown.value)
const classification = computed(() => (studio.view === 'run' ? (d.run.data.value?.classification ?? null) : (design.shown.value?.classification ?? design.validation.value?.classification ?? null)))
/** what the design's classification is for: a run of every selected carrier (the run record's rule) */
const scopeNote = computed(() => {
  if (studio.view !== 'design') return null
  const s = design.shown.value?.classification_scope as { carriers?: string[] } | undefined
  return s?.carriers?.length ? t('studio.result.scopeAll', { carriers: s.carriers.join(', ') }) : null
})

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
      <v-tabs v-model="tab" density="compact">
        <v-tab value="metrics">{{ t('studio.results.metrics') }}</v-tab>
        <v-tab value="cdf" data-testid="tab-cdf">{{ t('studio.results.cdf') }}</v-tab>
        <v-tab value="generations">{{ t('studio.results.generations') }}</v-tab>
        <v-tab value="autoplan" data-testid="tab-autoplan">{{ t('studio.results.autoplan') }}</v-tab>
        <v-tab value="profile" data-testid="tab-profile">{{ t('studio.profile.tab') }}</v-tab>
        <v-tab value="log">{{ t('studio.results.log') }}</v-tab>
      </v-tabs>
      <div class="tw:flex-1" />
      <v-btn-toggle v-model="studio.view" mandatory density="compact" class="tw:shrink-0" :aria-label="t('studio.results.from')">
        <v-btn value="design" height="26" data-testid="view-design">{{ t('studio.result.design') }}</v-btn>
        <v-btn value="run" height="26" :disabled="!d.viewedRuns.value.length" data-testid="view-run">{{ t('studio.result.run') }}</v-btn>
      </v-btn-toggle>
      <ToolbarSelect
        v-if="studio.view === 'run' && d.viewedRuns.value.length"
        :model-value="d.runId.value"
        :options="d.viewedRuns.value.map((r) => ({ value: r.run_id, title: `${(r.created_utc ?? '').slice(0, 16).replace('T', ' ')} · ${r.profile ?? ''} · ${r.backend}`, subtitle: r.run_id, ltr: true }))"
        :label="t('studio.results.from')"
        mono
        max-width="22rem"
        @update:model-value="(v) => (studio.runId = v)"
      />
    </div>

    <div v-if="tab === 'metrics'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <p v-if="studio.view === 'run' && !d.runId.value" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.results.noRun') }}</p>
      <table v-else class="metrics tw:w-full tw:text-xs" data-testid="metrics-table" :class="{ 'metrics--stale': studio.view === 'design' && !design.current.value && !!design.shown.value }">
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
            v-for="c in rows"
            :key="c.id"
            class="metrics__row tw:cursor-pointer"
            :class="{ 'metrics__row--on': studio.carrier === c.id }"
            tabindex="0"
            :aria-selected="studio.carrier === c.id"
            :data-carrier="c.id"
            @click="studio.carrier = c.id"
            @keydown.enter.prevent="studio.carrier = c.id"
            @keydown.space.prevent="studio.carrier = c.id"
          >
            <td class="tw:px-3 tw:py-1.5">
              <span class="tw:flex tw:items-center tw:gap-2">
                <span class="tw:size-2.5 tw:rounded-sm" :style="{ background: c.color }" />
                <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
                <span class="tw:text-ink-3"><Qty :value="(c.bandwidth_hz / 1e6).toFixed(0)" unit="MHz" /></span>
                <span v-if="c.candidate" class="tw:rounded-sm tw:border tw:border-class-custom/40 tw:px-1 tw:text-2xs tw:text-class-custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
              </span>
            </td>
            <template v-if="c.network">
              <td class="tw:px-2 tw:text-end tw:font-semibold" data-testid="metric-coverage"><Qty :value="pct(c.network.coverage_fraction)" unit="%" /></td>
              <td class="tw:px-2 tw:text-ink-3"><bdi dir="ltr" class="num">{{ c.network.coverage_definition === 'snr_db' ? 'SINR' : c.network.coverage_definition }} ≥ {{ c.network.coverage_threshold }} dB</bdi></td>
              <td class="tw:px-2 tw:text-end" data-testid="metric-sinr"><Qty :value="db(c.network.sinr_db_median)" unit="dB" /></td>
              <td class="tw:px-2 tw:text-end"><Qty :value="db(c.network.sinr_db_p5)" unit="dB" /></td>
              <td class="tw:px-2 tw:text-end"><Qty :value="db(c.network.rx_power_dbm_median)" unit="dBm" /></td>
              <td class="tw:px-2 tw:text-end"><Qty :value="mbps(c.network.rate_median_bps)" unit="Mbit/s" /></td>
              <td class="tw:px-2 tw:text-end tw:font-semibold" data-testid="metric-rate-p5"><Qty :value="mbps(c.network.rate_p5_bps)" unit="Mbit/s" /></td>
              <td class="tw:px-2 tw:text-end">
                <span v-if="c.network.rate_3gpp_caveat" class="tw:me-1 tw:text-warn" :title="t('studio.results.approx')">≈</span>
                <Qty :value="mbps(c.network.rate_3gpp_p5_bps)" unit="Mbit/s" />
              </td>
              <td class="tw:px-2 tw:text-end"><Qty :value="pct(c.network.interference_limited_share)" unit="%" /></td>
              <td class="tw:px-3"><bdi dir="ltr" class="mono tw:text-2xs">{{ c.transmitting.join(' ') }}</bdi> <span v-if="stateText(c)" class="tw:text-2xs tw:text-stale">{{ stateText(c) }}</span></td>
            </template>
            <td v-else colspan="10" class="tw:px-2 tw:text-2xs tw:text-ink-3">{{ stateText(c) }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="classification" class="tw:flex tw:items-center tw:gap-2 tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">
        <ClassificationBadge :result="classification.result" :label="classification.label" />
        <span v-if="studio.view === 'design' && design.shown.value" class="tw:truncate">{{ design.shown.value.source === 'cache' ? t('studio.result.cache') : t('studio.result.fromRun', { run: design.shown.value.run_id ?? '' }) }}</span>
        <span v-if="scopeNote" class="tw:truncate">{{ scopeNote }}</span>
      </div>
      <section v-if="details" class="tw:grid tw:gap-1 tw:px-3 tw:pb-2 tw:text-2xs tw:text-ink-2" data-testid="carrier-details" :data-carrier="studio.carrier">
        <dl class="tw:flex tw:flex-wrap tw:gap-x-5 tw:gap-y-1">
          <div class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.rxP5') }}</dt><dd><Qty :value="db(details.rxP5)" unit="dBm" /></dd></div>
          <div class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.noise') }}</dt><dd><Qty :value="db(details.noise)" unit="dBm" /></dd></div>
          <div class="tw:flex tw:gap-1" data-testid="detail-unreached"><dt class="tw:text-ink-3">{{ t('studio.details.unreached') }}</dt><dd><Qty :value="pct(details.unreached)" unit="%" /></dd></div>
          <div v-if="details.sectors !== null" class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.sectors') }}</dt><dd class="num">{{ details.sectors }}</dd></div>
          <div v-if="details.traceSeconds !== null" class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.traceTime') }}</dt><dd><Qty :value="details.traceSeconds.toFixed(0)" unit="s" /></dd></div>
          <div v-if="details.runTraceSeconds !== null" class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.runTraceTime') }}</dt><dd><Qty :value="details.runTraceSeconds.toFixed(0)" unit="s" /></dd></div>
          <div v-if="details.shares.length" class="tw:flex tw:gap-1"><dt class="tw:text-ink-3">{{ t('studio.details.servingShare') }}</dt><dd><span v-for="x in details.shares" :key="x.id" class="tw:me-2"><bdi dir="ltr" class="mono">{{ x.id }}</bdi> <Qty :value="pct(x.v)" unit="%" /></span></dd></div>
        </dl>
        <p v-for="o in details.others" :key="o.carrier" class="tw:text-warn" data-testid="other-carrier-note">
          {{ t('studio.details.otherCarrier', { carrier: carrierName(o.carrier), pct: (o.overlap * 100).toFixed(0), stations: o.stations.join(', ') }) }}
        </p>
      </section>
      <section v-if="deviations.length" class="tw:px-3 tw:pb-2 tw:text-2xs" data-testid="deviations">
        <h4 class="tw:font-semibold tw:text-ink-2">{{ t('studio.details.deviations', { n: deviations.length }) }}</h4>
        <ul class="tw:list-disc tw:ps-5 tw:text-ink-2">
          <li v-for="(dev, i) in deviations" :key="i" :dir="dev.recorded ? 'ltr' : undefined">{{ dev.text }}</li>
        </ul>
      </section>
      <section v-if="limitations.length" class="tw:px-3 tw:pb-2 tw:text-2xs" data-testid="limitations">
        <h4 class="tw:font-semibold tw:text-ink-2">{{ t('studio.details.limitations') }}</h4>
        <ul class="tw:list-disc tw:ps-5 tw:text-ink-2">
          <li v-for="(l, i) in limitations" :key="i">{{ l }}</li>
        </ul>
      </section>
      <p v-if="studio.view === 'design' && !design.current.value && design.shown.value" class="tw:px-3 tw:pb-2 tw:text-2xs tw:text-stale">{{ t('studio.result.staleNote') }}</p>
    </div>

    <div v-else-if="tab === 'cdf'" class="tw:grid tw:min-h-0 tw:flex-1 tw:grid-cols-2 tw:gap-2 tw:p-2">
      <p v-if="!cdfRows.length" class="tw:col-span-2 tw:p-2 tw:text-xs tw:text-ink-3" data-testid="cdf-none">{{ t('studio.result.noCdf') }}</p>
      <template v-else>
        <figure class="tw:flex tw:min-h-0 tw:flex-col" data-testid="cdf-sinr" :data-carriers="cdfRows.length" :data-source="studio.view">
          <figcaption class="tw:px-1 tw:text-2xs tw:text-ink-2">{{ t('studio.results.cdfSinr') }}<span v-if="studio.view === 'design'" class="tw:text-ink-3"> · {{ t('studio.result.cache') }}</span></figcaption>
          <Chart :option="sinrOption" class="tw:flex-1" export-name="cdf-sinr" />
          <p class="tw:px-1 tw:text-2xs tw:text-ink-3" data-testid="cdf-sinr-rule">{{ sinrRule }}</p>
          <p v-for="n in cdfNotes(sinr)" :key="n.id" class="tw:px-1 tw:text-2xs tw:text-ink-2" data-testid="cdf-sinr-note">{{ n.text }}</p>
        </figure>
        <figure class="tw:flex tw:min-h-0 tw:flex-col">
          <figcaption class="tw:px-1 tw:text-2xs tw:text-ink-2">{{ t('studio.results.cdfRate') }}</figcaption>
          <p class="tw:px-1 tw:text-2xs tw:text-ink-3">{{ t('studio.results.logAxisNote') }}</p>
          <Chart :option="rateOption" class="tw:flex-1" export-name="cdf-rate" />
          <p class="tw:px-1 tw:text-2xs tw:text-ink-3">{{ rateRule }}</p>
          <p v-for="n in cdfNotes(rate)" :key="n.id" class="tw:px-1 tw:text-2xs tw:text-ink-2" data-testid="cdf-rate-note">{{ n.text }}</p>
        </figure>
      </template>
    </div>

    <div v-else-if="tab === 'generations'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <p v-if="!generations.length" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.results.noGenerations') }}</p>
      <p v-if="generations.length && generationsStale" class="tw:px-3 tw:pt-2 tw:text-2xs tw:text-stale" data-testid="generations-stale">{{ t('studio.result.staleNote') }}</p>
      <table v-if="generations.length" class="metrics tw:w-full tw:text-xs" :class="{ 'metrics--stale': generationsStale }" data-testid="generations-table">
        <thead class="tw:sticky tw:top-0 tw:bg-surface-variant tw:text-ink-2">
          <tr>
            <th class="tw:px-3 tw:py-1.5 tw:text-start tw:font-medium">{{ t('studio.results.generation') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.coverage') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.sinrMedian') }}</th>
            <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('studio.results.rateP5') }}</th>
            <th class="tw:px-3 tw:text-start tw:font-medium">{{ studio.view === 'design' ? t('studio.results.servingShareStation') : t('studio.results.servingShare') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="g in generations" :key="g.generation" class="metrics__row">
            <td class="tw:px-3 tw:py-1.5 tw:font-medium"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="pct(g.coverage)" unit="%" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="db(g.sinr)" unit="dB" /></td>
            <td class="tw:px-2 tw:text-end"><Qty :value="mbps(g.rate)" unit="Mbit/s" /></td>
            <td class="tw:px-3">
              <span v-for="(share, cid) in g.shares" :key="cid" class="tw:me-3"><bdi dir="ltr" class="mono tw:text-2xs">{{ cid }}</bdi> <Qty :value="pct(share as number)" unit="%" /></span>
              <span v-if="g.missing.length" class="tw:text-2xs tw:text-warn">{{ t('studio.result.notInGeneration', { carriers: g.missing.join(', ') }) }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-else-if="tab === 'profile'" class="tw:flex tw:min-h-0 tw:flex-1 tw:flex-col tw:overflow-auto" data-testid="studio-profile">
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2 tw:border-b tw:border-line tw:px-3 tw:py-1 tw:text-2xs tw:text-ink-3">
        <span>{{ t('studio.profile.note') }}</span>
        <span v-if="profileSynthetic" class="tw:text-warn">{{ t('studio.profile.synthetic') }}</span>
        <div class="tw:flex-1" />
        <v-btn v-if="studio.profile" size="x-small" variant="text" data-testid="profile-repick" @click="studio.profile = { stationId: studio.profile.stationId, point: null }">{{ t('studio.profile.repick') }}</v-btn>
        <v-btn v-if="studio.profile" size="x-small" variant="text" data-testid="profile-close" @click="studio.profile = null">{{ t('studio.profile.close') }}</v-btn>
      </div>
      <p v-if="!studio.profile" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studio.profile.empty') }}</p>
      <LosProfile
        v-else
        class="tw:min-h-[220px] tw:flex-1"
        :area="studio.config?.area ?? null"
        :variant="studio.config?.variant ?? null"
        :station="profileStation"
        :point="studio.profile.point"
        :frequency-hz="profileFrequency"
        :rx-height-m="studio.config?.rx_height_m ?? null"
      />
    </div>
    <div v-else-if="tab === 'autoplan'" class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:p-2" data-testid="studio-autoplan">
      <AutoPlan :config="(studio.config as Record<string, unknown> | null) ?? null" :carrier="studio.carrier" @keep="keepPlan" />
      <p v-if="planNote" class="tw:mt-1 tw:text-2xs tw:text-bad" role="alert" data-testid="studio-plan-note">{{ planNote }}</p>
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
.metrics--stale tbody {
  opacity: 0.55;
}
.metrics__row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.metrics__row--on {
  background: rgba(var(--v-theme-primary), 0.08);
}
.log {
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
}
</style>
