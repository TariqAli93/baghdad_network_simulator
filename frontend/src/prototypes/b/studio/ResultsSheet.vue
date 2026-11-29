<script setup lang="ts">
/**
 * The scientific results sheet (Atlas: key figures first, details below). For the carrier shown on the map: coverage
 * with its criterion, SINR and Shannon-rate percentiles, the 3GPP-mapped rate with its caveat, the classification
 * badge and where the numbers come from (evaluated from the cache, the recorded arrays of a run, or a saved run).
 * Below, by choice: every carrier, the CDFs from the API, the figures by generation, the details and the honest notes
 * (deviations, limitations, stale results), and the run log. The computations are the production drawer's
 * (features/studio/ResultsDrawer.vue): every number is the backend's, the sheet only lays them out.
 */
import { useQueries } from '@tanstack/vue-query'
import { BarChart3 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobEvents } from '@/api/generated/jobs/jobs'
import type { Distribution, Job, JobEventItem, NetworkSummary } from '@/api/generated/model'
import { api } from '@/api/http'
import type { ChartOption } from '@/components/Chart.vue'
import { useStudioData } from '@/features/studio/data'
import { missingFromGeneration, useDesign, type ResultKind } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import { db, ghz, mbps, mhz, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import AtlasChart from '../ui/AtlasChart.vue'
import ClassBadge from '../ui/ClassBadge.vue'
import KeyFigure from '../ui/KeyFigure.vue'
import Segmented from '../ui/Segmented.vue'
import StateBlock from '../ui/StateBlock.vue'
import { useAtlasLayout } from './layout'
import Sheet from './Sheet.vue'

const props = defineProps<{ kind: ResultKind; job: Job | null; missing: number }>()
const emit = defineEmits<{ simulate: [] }>()
const collapsed = defineModel<boolean>('collapsed', { default: false })
const size = defineModel<number>('size', { default: 300 })
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const layout = useAtlasLayout()

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)

interface Row {
  id: string
  label: string
  frequency_hz: number
  bandwidth_hz: number
  color: string
  candidate: boolean
  network: (NetworkSummary & { coverage_definition?: string | null; coverage_threshold?: number | null }) | null
  transmitting: string[]
  state: string
  missing?: number
}
const candidate6g = computed(() => new Set((design.validation.value?.carriers ?? []).filter((c) => c.candidate_6g).map((c) => c.carrier_id)))
const designRows = computed<Row[]>(() => {
  const e = design.shown.value
  const others = (design.current.value?.other_carriers ?? {}) as Record<string, { state: string; summary?: NetworkSummary; missing?: number }>
  return studio.selectedCarriers.map((c) => {
    const own = e && e.carrier === c.id ? (e.summary as NetworkSummary) : (others[c.id]?.summary ?? null)
    const tr = design.traces.value?.carriers.find((x) => x.carrier_id === c.id)
    const state = e && e.carrier === c.id ? (design.current.value ? 'current' : 'stale') : (others[c.id]?.state ?? (tr && !tr.transmitting ? 'no_transmitter' : 'traces_missing'))
    return { id: c.id, label: c.label ?? c.id, frequency_hz: c.frequency_hz, bandwidth_hz: c.bandwidth_hz, color: colors.value[c.preset] ?? '#888', candidate: candidate6g.value.has(c.id), network: own, transmitting: (own?.transmitting_stations as string[] | undefined) ?? tr?.stations ?? [], state, missing: tr?.missing }
  })
})
const runRows = computed<Row[]>(() =>
  (d.run.data.value?.carriers ?? []).filter((c) => c.network).map((c) => ({
    id: c.id,
    label: c.label ?? c.id,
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
const shownRow = computed(() => rows.value.find((r) => r.id === studio.carrier) ?? null)
const net = computed(() => shownRow.value?.network ?? null)
const stale = computed(() => studio.view === 'design' && !design.current.value && !!design.shown.value)
const stateText = (r: Row) => (r.state === 'current' ? '' : r.state === 'stale' ? t('studio.results.stale') : r.state === 'no_transmitter' ? t('studio.result.noTransmitter') : t('studio.result.notSimulated', { n: r.missing ?? '?' }))

const classification = computed(() => (studio.view === 'run' ? (d.run.data.value?.classification ?? null) : (design.shown.value?.classification ?? design.validation.value?.classification ?? null)))
const source = computed(() => {
  if (studio.view === 'run') {
    const r = d.viewedRuns.value.find((x) => x.run_id === d.runId.value)
    return r ? t('protoB.results.fromSavedRun') : t('studio.results.noRun')
  }
  const e = design.shown.value
  if (!e) return null
  return e.source === 'cache' ? t('studio.result.cache') : t('protoB.results.fromRunArrays')
})
const runTime = computed(() => (d.viewedRuns.value.find((x) => x.run_id === d.runId.value)?.created_utc ?? '').slice(0, 16).replace('T', ' '))
const criterion = computed(() => {
  const n = net.value
  if (!n || n.coverage_threshold == null) return null
  return `${n.coverage_definition === 'snr_db' ? 'SINR' : (n.coverage_definition ?? 'SINR')} ≥ ${String(n.coverage_threshold).replace('-', '−')} dB`
})

// ------------------------------------------------------------------ CDFs (bns.app.results.cdf through the API)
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
  studio.view === 'run' ? runRows.value.map((c) => ({ id: c.id, frequency_hz: c.frequency_hz, color: c.color, url: `/api/v1/runs/${encodeURIComponent(d.runId.value)}/distributions/${encodeURIComponent(c.id)}` })) : designCdfRows.value,
)
function distributions(metric: string) {
  return useQueries({
    queries: computed(() =>
      layout.resultsView !== 'cdf' || collapsed.value
        ? []
        : cdfRows.value.map((c) => ({ queryKey: ['distribution', c.url, metric], staleTime: Infinity, retry: false, queryFn: ({ signal }: { signal: AbortSignal }) => api.get<Distribution>(`${c.url}/${metric}`, undefined, signal) })),
    ),
  })
}
const sinr = distributions('sinr_db')
const rate = distributions('rate_bps')
function cdfOption(results: { data?: Distribution }[], scale: number, unit: string, log: boolean, share: string): ChartOption {
  return {
    grid: { left: 46, right: 18, top: 30, bottom: 30 },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 6, scale: true },
    yAxis: { type: 'value', min: 0, max: 1, name: `F · ${share}`, nameTextStyle: { align: 'left' }, splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
    series: results.flatMap((r, i) => {
      const c = cdfRows.value[i]
      if (!r.data || !c) return []
      return [{ type: 'line' as const, name: `${ghz(c.frequency_hz)} GHz`, showSymbol: false, step: 'end' as const, lineStyle: { width: 2, color: c.color }, itemStyle: { color: c.color }, emphasis: { focus: 'series' as const }, data: r.data.x.map((x, k) => [x * scale, r.data!.f[k]!]) }]
    }),
  }
}
const shareLabel = (results: { data?: Distribution }[]) => (results.every((r) => !r.data || r.data.share_of === 'outdoor') ? t('studio.cdf.shareOutdoor') : t('studio.cdf.shareWithValue'))
function cdfNotes(results: { data?: Distribution }[]): { id: string; carrier: string; text: string }[] {
  return results.flatMap((r, i) => {
    const c = cdfRows.value[i]
    const dd = r.data
    if (!c || !dd) return []
    const parts = [t('studio.cdf.cells', { n: dd.denominator, outdoor: dd.outdoor_cells })]
    if (dd.floored) parts.push(t('studio.cdf.floored', { n: dd.floored }))
    if (dd.dropped) parts.push(t('studio.cdf.dropped', { n: dd.dropped }))
    if (!dd.floored && dd.non_finite_cells) parts.push(t('studio.cdf.withoutValue', { n: dd.non_finite_cells }))
    return [{ id: c.id, carrier: `${ghz(c.frequency_hz)} GHz`, text: parts.join(' · ') }]
  })
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false, shareLabel(sinr.value)))
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true, shareLabel(rate.value)))
const sinrRule = computed(() => sinr.value.find((r) => r.data)?.data?.rule ?? '')
const rateRule = computed(() => rate.value.find((r) => r.data)?.data?.rule ?? '')
const cdfLoading = computed(() => [...sinr.value, ...rate.value].some((r) => (r as { isPending?: boolean }).isPending))

// ------------------------------------------------------------------ generations, details, notes
const carrierGenerations = computed(() =>
  studio.view === 'run' ? (d.run.data.value?.carriers ?? []).map((c) => ({ id: c.id, generation: c.generation ?? '' })) : (design.validation.value?.carriers ?? []).map((c) => ({ id: c.carrier_id, generation: c.generation })),
)
const generations = computed(() => {
  const list =
    studio.view === 'run'
      ? (d.run.data.value?.generations ?? []).map((g) => ({ generation: g.generation, carriers: g.carriers, coverage: g.coverage_fraction, sinr: g.sinr_db_median, rate: g.rate_p5_bps, shares: g.served_share_per_carrier ?? {} }))
      : (design.shown.value?.generations ?? []).map((g) => {
          const s = g.summary as { coverage_fraction?: number; sinr_db_median?: number; rate_p5_bps?: number }
          return { generation: g.generation, carriers: g.carriers, coverage: s.coverage_fraction, sinr: s.sinr_db_median, rate: s.rate_p5_bps, shares: g.served_share_per_station ?? {} }
        })
  return list.map((g) => ({ ...g, missing: missingFromGeneration(g.generation, g.carriers, carrierGenerations.value) }))
})
type Summary = NetworkSummary & { sectors?: number; served_share_per_site?: number[] | null }
const details = computed(() => {
  const n = net.value as Summary | null
  if (!n) return null
  const ev = studio.view === 'design' ? design.shown.value : null
  const ids = ev?.station_ids ?? []
  return {
    rxP5: n.rx_power_dbm_p5,
    rxMedian: n.rx_power_dbm_median,
    noise: n.noise_dbm,
    unreached: n.unreached_fraction,
    interference: n.interference_limited_share,
    sectors: n.sectors ?? null,
    traceSeconds: ev ? ev.trace_seconds : null,
    runTraceSeconds: studio.view === 'run' ? ((d.run.data.value?.timing as { trace_wall_seconds?: number } | null)?.trace_wall_seconds ?? null) : null,
    shares: ev ? (n.served_share_per_site ?? []).map((v, i) => ({ id: ids[i] ?? `#${i + 1}`, v })).filter((x) => x.v > 0) : [],
    others: (n.other_carriers ?? []) as { carrier: string; overlap: number; stations: string[] }[],
  }
})
const carrierName = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${ghz(c.frequency_hz)} GHz / ${mhz(c.bandwidth_hz)} MHz` : id
}
const deviations = computed(() => {
  if (studio.view === 'design') {
    const texts = (design.shown.value?.deviation_texts ?? design.validation.value?.deviation_texts ?? []) as { text: string; ar: string; en: string }[]
    return texts.map((x) => ({ text: ui.lang === 'ar' ? x.ar : x.en, recorded: false }))
  }
  return (classification.value?.deviations ?? []).map((x) => ({ text: x, recorded: true }))
})
const limitations = computed(() => (studio.view === 'design' ? (design.validation.value?.limitations ?? []).map((l) => (ui.lang === 'ar' ? l.ar : l.en)) : []))
const scopeNote = computed(() => {
  if (studio.view !== 'design') return null
  const s = design.shown.value?.classification_scope as { carriers?: string[] } | undefined
  return s?.carriers?.length ? t('studio.result.scopeAll', { carriers: s.carriers.join(', ') }) : null
})

// ------------------------------------------------------------------ the run log
const jobEvents = useListJobEvents(() => props.job?.job_id ?? '', { limit: 1000 }, { query: { enabled: computed(() => layout.resultsView === 'log' && !!props.job) } })
type Attempt = { batch?: number; jobs?: number; attempt?: number; exit_code?: number; seconds?: number }
const attempts = computed(() => (props.job?.attempts ?? []) as Attempt[])
const exitCode = (c: number | undefined) => (c == null ? '–' : c > 255 ? `0x${c.toString(16).toUpperCase()}` : String(c))
function logLine(e: JobEventItem): string {
  const p = e.payload as { text?: string; from?: string | null; to?: string; reason?: string }
  if (e.type === 'state') return `── ${p.from ?? '·'} → ${p.to}${p.reason ? ` (${p.reason})` : ''}`
  return typeof p.text === 'string' ? p.text : `── ${e.type}`
}
const logText = computed(() => (jobEvents.data.value?.items ?? []).map(logLine).join('\n'))

const views = computed(() => [
  { value: 'carriers' as const, label: t('protoB.results.carriers') },
  { value: 'cdf' as const, label: t('studio.results.cdf') },
  { value: 'generations' as const, label: t('studio.results.generations') },
  { value: 'notes' as const, label: t('protoB.results.notes'), title: t('protoB.results.notesTitle') },
  { value: 'log' as const, label: t('studio.results.log') },
])
/** the pill keeps the headline: coverage and the 5th-percentile SINR of the shown carrier */
const pill = computed(() => {
  const n = net.value
  if (!n) return stateLine.value
  // each quantity is a left-to-right isolate (U+2066 … U+2069) inside the plain-text pill, as <bdi> would be in markup
  const q = (s: string) => `\u2066${s}\u2069`
  return `${t('studio.results.coverage')} ${q(`${pct(n.coverage_fraction) ?? '—'} %`)} · ${q(`SINR p5 ${(db(n.sinr_db_p5) ?? '—').replace('-', '−')} dB`)}`
})
const stateLine = computed(() => {
  switch (props.kind) {
    case 'stale':
      return t('studio.result.stale', { n: props.missing })
    case 'not_simulated':
      return t('studio.result.notSimulated', { n: props.missing })
    case 'running':
      return t('studio.result.running')
    case 'empty':
      return t('studio.result.empty')
    case 'no_carrier':
      return t('studio.result.noCarrier')
    case 'no_transmitter':
      return t('studio.result.noTransmitter')
    case 'invalid':
      return t('studio.result.invalid')
    case 'checking':
      return t('studio.result.checking')
    default:
      return ''
  }
})
const noResult = computed(() => (studio.view === 'run' ? !d.runId.value : !design.shown.value))
</script>

<template>
  <Sheet v-model:collapsed="collapsed" v-model:size="size" :title="t('protoB.results.title')" :icon="BarChart3" :meta="pill" resize="block-start" :min="200" :max="620" testid="b-results">
    <template #meta>
      <ClassBadge v-if="classification" :result="classification.result" :label="classification.label" size="sm" />
      <span v-if="source" class="rs__source" :title="scopeNote ?? source">{{ source }}<template v-if="studio.view === 'run' && runTime">{{ ' ' }}<bdi dir="ltr" class="b-num">{{ runTime }}</bdi></template></span>
    </template>
    <template #actions>
      <Segmented v-model="layout.resultsView" :options="views" :label="t('protoB.results.view')" size="sm" class="rs__views" testid="b-results-view" />
    </template>

    <div class="rs">
      <StateBlock v-if="studio.view === 'run' && !d.runId.value" kind="empty" :title="t('studio.results.noRun')" :text="t('protoB.results.noRunText')" compact />
      <StateBlock v-else-if="studio.view === 'design' && noResult" :kind="kind === 'invalid' ? 'blocked' : kind === 'checking' || kind === 'running' ? 'loading' : 'empty'" :title="stateLine || t('studio.result.checking')" :text="kind === 'not_simulated' ? t('protoB.results.notSimulatedText') : null" compact>
        <button v-if="kind === 'not_simulated'" type="button" class="b-btn b-btn--primary" @click="emit('simulate')">{{ t('protoB.results.goSimulate') }}</button>
      </StateBlock>

      <template v-else>
        <div class="rs__lead" :class="{ 'rs__lead--stale': stale }" data-testid="b-key-figures" :data-carrier="studio.carrier">
          <div v-if="shownRow" class="rs__carrier">
            <span class="rs__sw" :style="{ background: shownRow.color }" aria-hidden="true" />
            <span class="rs__cname">{{ shownRow.label }}</span>
            <bdi dir="ltr" class="rs__cq">{{ ghz(shownRow.frequency_hz) }} GHz · {{ mhz(shownRow.bandwidth_hz) }} MHz</bdi>
            <span v-if="shownRow.candidate" class="b-tag b-tag--custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
            <span v-if="stale" class="b-tag b-tag--stale">{{ t('protoB.results.staleTag') }}</span>
          </div>
          <div v-if="net" class="rs__figures">
            <KeyFigure :label="t('studio.results.coverage')" :value="pct(net.coverage_fraction)" unit="%" :note="criterion" :dim="stale" />
            <KeyFigure :label="t('studio.results.sinrP5')" :value="db(net.sinr_db_p5)" unit="dB" :dim="stale" />
            <KeyFigure :label="t('studio.results.sinrMedian')" :value="db(net.sinr_db_median)" unit="dB" :dim="stale" />
            <KeyFigure :label="t('studio.results.rateP5')" :value="mbps(net.rate_p5_bps)" unit="Mbit/s" :dim="stale" />
            <KeyFigure :label="t('studio.results.rateMedian')" :value="mbps(net.rate_median_bps)" unit="Mbit/s" :dim="stale" />
            <KeyFigure :label="t('studio.results.rate3gppP5')" :value="mbps(net.rate_3gpp_p5_bps)" unit="Mbit/s" size="md" :approx="!!net.rate_3gpp_caveat" :approx-title="t('studio.results.approx')" :note="net.rate_3gpp_caveat ? t('protoB.results.nrApprox') : null" :dim="stale" />
          </div>
          <p v-else-if="shownRow" class="b-note">{{ stateText(shownRow) || t('studio.result.checking') }}</p>
          <p v-if="stale" class="rs__stale" role="status">{{ t('studio.result.staleNote') }}</p>
        </div>

        <div v-if="layout.resultsView === 'carriers'" class="rs__view">
          <table class="b-table" :class="{ 'b-table--stale': stale }" data-testid="b-carrier-table">
            <thead>
              <tr>
                <th>{{ t('studio.carrier') }}</th>
                <th class="num">{{ t('studio.results.coverage') }}</th>
                <th class="num">{{ t('studio.results.sinrP5') }}</th>
                <th class="num">{{ t('studio.results.sinrMedian') }}</th>
                <th class="num">{{ t('studio.results.rateP5') }}</th>
                <th class="num">{{ t('studio.results.interferenceLimited') }}</th>
                <th>{{ t('studio.results.transmitting') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.id" :class="{ on: studio.carrier === r.id }" tabindex="0" :aria-selected="studio.carrier === r.id" :data-carrier="r.id" @click="studio.carrier = r.id" @keydown.enter.prevent="studio.carrier = r.id">
                <td>
                  <span class="rs__tc"><span class="rs__sw" :style="{ background: r.color }" aria-hidden="true" /><bdi dir="ltr" class="b-num">{{ ghz(r.frequency_hz) }} GHz</bdi><span class="rs__tl">{{ r.label }}</span></span>
                </td>
                <template v-if="r.network">
                  <td class="num strong"><bdi dir="ltr">{{ pct(r.network.coverage_fraction) ?? '—' }} %</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ (db(r.network.sinr_db_p5) ?? '—').replace('-', '−') }} dB</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ (db(r.network.sinr_db_median) ?? '—').replace('-', '−') }} dB</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ mbps(r.network.rate_p5_bps) ?? '—' }} Mbit/s</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ pct(r.network.interference_limited_share) ?? '—' }} %</bdi></td>
                  <td><bdi dir="ltr" class="rs__ids">{{ r.transmitting.join(' ') }}</bdi> <span v-if="stateText(r)" class="rs__st">{{ stateText(r) }}</span></td>
                </template>
                <td v-else colspan="6" class="rs__st">{{ stateText(r) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else-if="layout.resultsView === 'cdf'" class="rs__view rs__cdf" data-testid="b-cdf">
          <StateBlock v-if="!cdfRows.length" kind="empty" :title="t('studio.result.noCdf')" compact class="rs__span" />
          <template v-else>
            <figure class="rs__fig">
              <figcaption>{{ t('studio.results.cdfSinr') }}</figcaption>
              <AtlasChart :option="sinrOption" height="240px" export-name="cdf-sinr" :label="t('studio.results.cdfSinr')" />
              <p class="b-note" dir="auto">{{ sinrRule }}</p>
              <p v-for="n in cdfNotes(sinr)" :key="n.id" class="b-note b-num"><bdi dir="ltr">{{ n.carrier }}</bdi>: {{ n.text }}</p>
            </figure>
            <figure class="rs__fig">
              <figcaption>{{ t('studio.results.cdfRate') }} <span class="rs__axis">{{ t('studio.results.logAxisNote') }}</span></figcaption>
              <AtlasChart :option="rateOption" height="240px" export-name="cdf-rate" :label="t('studio.results.cdfRate')" />
              <p class="b-note" dir="auto">{{ rateRule }}</p>
              <p v-for="n in cdfNotes(rate)" :key="n.id" class="b-note b-num"><bdi dir="ltr">{{ n.carrier }}</bdi>: {{ n.text }}</p>
            </figure>
            <p v-if="cdfLoading" class="b-note rs__span">{{ t('common.loading') }}</p>
          </template>
        </div>

        <div v-else-if="layout.resultsView === 'generations'" class="rs__view">
          <StateBlock v-if="!generations.length" kind="empty" :title="t('studio.results.noGenerations')" compact />
          <table v-else class="b-table" :class="{ 'b-table--stale': stale }" data-testid="b-generations">
            <thead>
              <tr>
                <th>{{ t('studio.results.generation') }}</th>
                <th class="num">{{ t('studio.results.coverage') }}</th>
                <th class="num">{{ t('studio.results.sinrMedian') }}</th>
                <th class="num">{{ t('studio.results.rateP5') }}</th>
                <th>{{ studio.view === 'design' ? t('studio.results.servingShareStation') : t('studio.results.servingShare') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="g in generations" :key="g.generation">
                <td class="strong"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></td>
                <td class="num"><bdi dir="ltr">{{ pct(g.coverage) ?? '—' }} %</bdi></td>
                <td class="num"><bdi dir="ltr">{{ (db(g.sinr) ?? '—').replace('-', '−') }} dB</bdi></td>
                <td class="num"><bdi dir="ltr">{{ mbps(g.rate) ?? '—' }} Mbit/s</bdi></td>
                <td>
                  <span v-for="(share, cid) in g.shares" :key="cid" class="rs__share"><bdi dir="ltr">{{ cid }} {{ pct(share as number) }} %</bdi></span>
                  <span v-if="g.missing.length" class="rs__st rs__st--warn">{{ t('studio.result.notInGeneration', { carriers: g.missing.join(', ') }) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else-if="layout.resultsView === 'notes'" class="rs__view rs__notes" data-testid="b-notes">
          <section v-if="details">
            <h3 class="b-sec__title">{{ t('protoB.results.details') }}</h3>
            <dl class="b-rows">
              <div><dt>{{ t('studio.results.rxMedian') }}</dt><dd><bdi dir="ltr" class="b-num">{{ (db(details.rxMedian) ?? '—').replace('-', '−') }} dBm</bdi></dd></div>
              <div><dt>{{ t('studio.details.rxP5') }}</dt><dd><bdi dir="ltr" class="b-num">{{ (db(details.rxP5) ?? '—').replace('-', '−') }} dBm</bdi></dd></div>
              <div><dt>{{ t('studio.details.noise') }}</dt><dd><bdi dir="ltr" class="b-num">{{ (db(details.noise) ?? '—').replace('-', '−') }} dBm</bdi></dd></div>
              <div><dt>{{ t('studio.details.unreached') }}</dt><dd><bdi dir="ltr" class="b-num">{{ pct(details.unreached) ?? '—' }} %</bdi></dd></div>
              <div><dt>{{ t('studio.results.interferenceLimited') }}</dt><dd><bdi dir="ltr" class="b-num">{{ pct(details.interference) ?? '—' }} %</bdi></dd></div>
              <div v-if="details.sectors !== null"><dt>{{ t('studio.details.sectors') }}</dt><dd class="b-num">{{ details.sectors }}</dd></div>
              <div v-if="details.traceSeconds !== null"><dt>{{ t('studio.details.traceTime') }}</dt><dd><bdi dir="ltr" class="b-num">{{ details.traceSeconds.toFixed(0) }} s</bdi></dd></div>
              <div v-if="details.runTraceSeconds !== null"><dt>{{ t('studio.details.runTraceTime') }}</dt><dd><bdi dir="ltr" class="b-num">{{ details.runTraceSeconds.toFixed(0) }} s</bdi></dd></div>
              <div v-if="details.shares.length"><dt>{{ t('studio.details.servingShare') }}</dt><dd><bdi v-for="x in details.shares" :key="x.id" dir="ltr" class="rs__share">{{ x.id }} {{ pct(x.v) }} %</bdi></dd></div>
            </dl>
            <p v-for="o in details.others" :key="o.carrier" class="b-note b-note--warn">{{ t('studio.details.otherCarrier', { carrier: carrierName(o.carrier), pct: (o.overlap * 100).toFixed(0), stations: o.stations.join(', ') }) }}</p>
          </section>
          <section v-if="classification">
            <h3 class="b-sec__title">{{ t('protoB.results.classification') }}</h3>
            <p class="rs__cls"><ClassBadge :result="classification.result" :label="classification.label" /> <bdi dir="ltr" class="b-note">{{ classification.label }}</bdi></p>
            <p v-if="scopeNote" class="b-note">{{ scopeNote }}</p>
          </section>
          <section v-if="deviations.length" data-testid="b-deviations">
            <h3 class="b-sec__title">{{ t('studio.details.deviations', { n: deviations.length }) }}</h3>
            <ul class="rs__list">
              <li v-for="(dev, i) in deviations" :key="i" :dir="dev.recorded ? 'ltr' : undefined">{{ dev.text }}</li>
            </ul>
          </section>
          <section v-if="limitations.length" data-testid="b-limitations">
            <h3 class="b-sec__title">{{ t('studio.details.limitations') }}</h3>
            <ul class="rs__list">
              <li v-for="(l, i) in limitations" :key="i">{{ l }}</li>
            </ul>
          </section>
        </div>

        <div v-else class="rs__view" data-testid="b-log">
          <StateBlock v-if="!job" kind="empty" :title="t('job.none')" compact />
          <template v-else>
            <p class="rs__jobline">
              <strong>{{ t(`job.${job.state}`) }}</strong> · <span class="b-num">{{ t('job.traces', { done: job.done, total: job.total }) }}</span>
              <template v-if="job.retries"> · {{ t('job.retries', { n: job.retries }) }}</template>
              <template v-if="job.output_run"> · {{ t('job.output') }} <bdi dir="ltr">{{ job.output_run }}</bdi></template>
            </p>
            <p v-if="job.error" class="b-note b-note--bad" dir="ltr">{{ job.error }}</p>
            <table v-if="attempts.length" class="b-table b-table--compact">
              <thead>
                <tr><th>{{ t('job.attempts') }}</th><th class="num">batch</th><th class="num">jobs</th><th class="num">{{ t('job.exitCode') }}</th><th class="num">s</th></tr>
              </thead>
              <tbody>
                <tr v-for="(a, i) in attempts" :key="i">
                  <td>{{ t('job.attempt', { n: a.attempt ?? i + 1 }) }}</td>
                  <td class="num">{{ a.batch ?? '–' }}</td>
                  <td class="num">{{ a.jobs ?? '–' }}</td>
                  <td class="num" :class="a.exit_code === 0 ? 'ok' : 'bad'"><bdi dir="ltr">{{ exitCode(a.exit_code) }}</bdi></td>
                  <td class="num">{{ a.seconds ?? '–' }}</td>
                </tr>
              </tbody>
            </table>
            <pre class="rs__log" dir="ltr" :aria-label="t('job.log')">{{ logText || job.log_tail.join('\n') }}</pre>
          </template>
        </div>
      </template>
    </div>
  </Sheet>
</template>

<style scoped>
.rs {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 14px 16px 16px;
  container-type: inline-size;
}
.rs__source {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rs__views {
  margin-inline-end: 4px;
}
.rs__lead {
  display: grid;
  gap: 10px;
}
.rs__carrier {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.rs__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  flex: none;
}
.rs__cname {
  font-size: 15px;
  font-weight: 600;
}
.rs__cq {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.rs__figures {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 16px;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.rs__stale {
  font-size: 13px;
  color: rgb(var(--v-theme-stale));
  font-weight: 500;
}
.rs__view {
  min-inline-size: 0;
}
.rs__cdf {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
.rs__span {
  grid-column: 1 / -1;
}
.rs__fig {
  display: grid;
  gap: 4px;
  min-inline-size: 0;
}
.rs__fig figcaption {
  font-size: 14px;
  font-weight: 600;
}
.rs__axis {
  font-size: 12px;
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
}
.rs__chart {
  block-size: 240px;
}
.rs__tc {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.rs__tl {
  color: rgb(var(--v-theme-ink-3));
  font-size: 12px;
}
.rs__ids {
  font-size: 12px;
  color: rgb(var(--v-theme-ink-2));
}
.rs__st {
  font-size: 12px;
  color: rgb(var(--v-theme-stale));
}
.rs__st--warn {
  color: rgb(var(--v-theme-warning));
}
.rs__share {
  display: inline-block;
  margin-inline-end: 12px;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.rs__notes {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
  gap: 16px 28px;
  align-items: start;
}
.rs__notes section {
  display: grid;
  gap: 8px;
}
.rs__cls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.rs__list {
  display: grid;
  gap: 6px;
  padding-inline-start: 18px;
  list-style: disc;
  font-size: 13px;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
}
.rs__jobline {
  font-size: 14px;
  margin-block-end: 8px;
}
.rs__log {
  margin-block-start: 8px;
  padding: 10px 12px;
  max-block-size: 220px;
  overflow: auto;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  font: 12px/1.55 var(--b-font-text);
  font-variant-numeric: tabular-nums;
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
}
@container (max-width: 1100px) {
  .rs__figures {
    gap: 12px;
    padding: 10px 12px;
  }
  .rs__figures :deep(.kf__num) {
    font-size: 24px;
  }
}
@container (max-width: 760px) {
  .rs__figures {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
