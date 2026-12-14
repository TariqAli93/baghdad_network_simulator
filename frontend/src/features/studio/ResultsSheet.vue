<script setup lang="ts">
/**
 * The scientific results sheet (Atlas: key figures first, details below). For the carrier shown on the map: coverage
 * with its criterion, SINR and Shannon-rate percentiles, the 3GPP-mapped rate with its caveat; where the numbers come
 * from (evaluated from the path-gain cache, the recorded arrays of a run of exactly this design, or a saved run) and the
 * classification. Then one view at a time: every carrier, the CDFs (bns.app.results.cdf through the API), the figures
 * by generation, the notes (details, interference from other carriers, classification, deviations, limitations),
 * automatic planning from the cache (features/planning/AutoPlan), the line-of-sight profile (LosProfile) and the run
 * log. Every number is the backend's; the sheet only lays them out.
 */
import { useQueries } from '@tanstack/vue-query'
import { BarChart3 } from '@lucide/vue'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobEvents } from '@/api/generated/jobs/jobs'
import type { Distribution, Job, JobEventItem, NetworkSummary } from '@/api/generated/model'
import { api } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import Segmented from '@/components/Segmented.vue'
import Sheet from '@/components/Sheet.vue'
import StateBlock from '@/components/StateBlock.vue'
import AutoPlan from '@/features/planning/AutoPlan.vue'
import { applyKeptPlan } from '@/features/planning/data'
import LosProfile from '@/features/planning/LosProfile.vue'
import type { KeptPlan } from '@/features/planning/reevaluate'
import { coverageShare, criterion as coverageCriterion, type CoverageFields } from '@/features/analysis/runs'
import { useStudioData } from '@/features/studio/data'
import { missingFromGeneration, useDesign, type ResultKind } from '@/features/studio/design'
import { useStudioLayout, type ResultsView, type StageId } from '@/features/studio/stages'
import { useStudioStore } from '@/features/studio/store'
import { ltr, minus, minutes } from '@/features/studio/text'
import { db, ghz, mbps, mhz, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ kind: ResultKind; job: Job | null; missing: number }>()
// simulate: open the Simulate stage; stage: open the stage that is missing something; fix: open the first stage with errors
const emit = defineEmits<{ simulate: []; stage: [id: StageId]; fix: [] }>()
const collapsed = defineModel<boolean>('collapsed', { default: false })
const size = defineModel<number>('size', { default: 300 })
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const layout = useStudioLayout()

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
/** the recorded coverage criterion (SINR, received power or both); a summary without a definition is the SINR one */
const criterion = (n: Row['network']) => (n ? coverageCriterion({ ...(n as CoverageFields), coverage_definition: n.coverage_definition ?? 'sinr_db' }) : null)
/** the coverage share under each criterion of the shown carrier: a value, "not set" (null) or "not recorded" (absent) */
const shares = computed(() => {
  const n = net.value as CoverageFields | null
  const keys = [
    ['coverage_sinr_fraction', 'shareSinr'],
    ['coverage_rx_power_fraction', 'shareRx'],
    ['coverage_combined_fraction', 'shareCombined'],
  ] as const
  return keys.map(([key, label]) => {
    const s = coverageShare(n, key)
    return { key, label: t(`studio.results.${label}`), value: s.kind === 'value' ? `${pct(s.value) ?? '—'} %` : null, text: s.kind === 'notSet' ? t('studio.results.notSet') : s.kind === 'notRecorded' ? t('studio.results.notRecorded') : null }
  })
})
/** the SINR threshold lies below the network's interference floor: SINR coverage near 100 % is expected, say why */
const floorNote = computed(() => {
  const n = net.value as CoverageFields | null
  if (!n?.sinr_threshold_below_interference_floor || n.sinr_interference_floor_db == null) return null
  return t('studio.results.floorNote', { floor: ltr(`${minus(db(n.sinr_interference_floor_db))} dB`) })
})

const classification = computed(() => (studio.view === 'run' ? (d.run.data.value?.classification ?? null) : (design.shown.value?.classification ?? design.validation.value?.classification ?? null)))
/** what the design's classification is for: a run of every selected carrier (the run record's rule) */
const scopeNote = computed(() => {
  if (studio.view !== 'design') return null
  const s = design.shown.value?.classification_scope as { carriers?: string[] } | undefined
  return s?.carriers?.length ? t('studio.result.scopeAll', { carriers: ltr(s.carriers.join(', ')) }) : null
})
const runTime = computed(() => minutes(d.viewedRuns.value.find((x) => x.run_id === d.runId.value)?.created_utc))
const source = computed(() => {
  if (studio.view === 'run') return d.runId.value ? t('studio.results.fromSavedRun') : null
  const e = design.shown.value
  if (!e) return null
  return e.source === 'cache' ? t('studio.result.cache') : t('studio.results.fromRunArrays')
})

// ------------------------------------------------------------------ CDFs over outdoor cells (bns.app.results.cdf)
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
/** what F is the share of (every outdoor cell, or those with a value), from the answers (bns comparison_cdf) */
const shareLabel = (results: { data?: Distribution }[]) => (results.every((r) => !r.data || r.data.share_of === 'outdoor') ? t('studio.cdf.shareOutdoor') : t('studio.cdf.shareWithValue'))
/** per carrier: the cells counted, and those floored or left out (never silently) */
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
  return ltr(c ? `${ghz(c.frequency_hz)} GHz / ${mhz(c.bandwidth_hz)} MHz` : id)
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

// ------------------------------------------------------------------ automatic planning (kept as one undoable edit)
/** the kept plan's patch (the planned carrier's on/off only) is applied by the core to the design AS IT IS NOW, then
 * stored as one undoable edit; if the design changed while the request was out, it is applied again to the newer
 * design, so no edit made meanwhile is lost */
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

// ------------------------------------------------------------------ the line-of-sight profile (A11)
const profileStation = computed(() => {
  const s = studio.stations.find((x) => x.station_id === studio.profile?.stationId)
  return s ? { station_id: s.station_id, x: s.x, y: s.y, antenna_height_m: s.antenna_height_m } : null
})
const profileFrequency = computed(() => d.carriers.value.find((c) => c.id === studio.carrier)?.frequency_hz ?? null)
const profileSynthetic = computed(() => (design.validation.value?.dataset?.synthetic_percent ?? 0) > 0)

// ------------------------------------------------------------------ the run log
const jobEvents = useListJobEvents(() => props.job?.job_id ?? '', { limit: 1000 }, { query: { enabled: computed(() => layout.resultsView === 'log' && !!props.job && !collapsed.value) } })
type Attempt = { batch?: number; jobs?: number; attempt?: number; exit_code?: number; seconds?: number }
const attempts = computed(() => (props.job?.attempts ?? []) as Attempt[])
const checkpoint = computed(() => props.job?.checkpoints.at(-1) ?? null)
/** Windows exit codes of crashed workers are NTSTATUS values: shown in hexadecimal (0xC0000409) */
const exitCode = (c: number | undefined) => (c == null ? '–' : c > 255 ? `0x${c.toString(16).toUpperCase()}` : String(c))
function logLine(e: JobEventItem): string {
  const p = e.payload as { text?: string; from?: string | null; to?: string; reason?: string }
  if (e.type === 'state') return `── ${p.from ?? '·'} → ${p.to}${p.reason ? ` (${p.reason})` : ''}`
  return typeof p.text === 'string' ? p.text : `── ${e.type}`
}
const logText = computed(() => (jobEvents.data.value?.items ?? []).map(logLine).join('\n'))

// ------------------------------------------------------------------ views, headline, states
const views = computed(() => [
  { value: 'carriers' as ResultsView, label: t('studio.results.carriers') },
  { value: 'cdf' as ResultsView, label: t('studio.results.cdf') },
  { value: 'generations' as ResultsView, label: t('studio.results.generations') },
  { value: 'notes' as ResultsView, label: t('studio.results.notes'), title: t('studio.results.notesTitle') },
  { value: 'autoplan' as ResultsView, label: t('studio.results.autoplan') },
  { value: 'profile' as ResultsView, label: t('studio.profile.tab') },
  { value: 'log' as ResultsView, label: t('studio.results.log') },
])
const resultView = computed(() => ['carriers', 'cdf', 'generations', 'notes'].includes(layout.resultsView))
/** the views row scrolls when the sheet is narrow: the chosen view is always scrolled into sight */
const viewsEl = ref<HTMLElement | null>(null)
function revealView(): void {
  void nextTick(() => viewsEl.value?.querySelector('[aria-checked="true"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }))
}
watch(() => layout.resultsView, revealView)
onMounted(revealView)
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
    default:
      return t('studio.result.checking')
  }
})
/** the pill keeps the headline: coverage and the 5th-percentile SINR of the shown carrier (quantities isolated) */
const pill = computed(() => {
  const n = net.value
  if (!n) return studio.view === 'run' && !d.runId.value ? t('studio.results.noRun') : stateLine.value
  return `${t('studio.results.coverage')} ${ltr(`${pct(n.coverage_fraction) ?? '—'} %`)} · ${ltr(`SINR p5 ${minus(db(n.sinr_db_p5))} dB`)}`
})
/** the next step for an empty design result: the stage that supplies what is missing (no stations, no carrier, ...) */
const missingStep = computed<{ stage: StageId | null; label: string } | null>(() => {
  switch (props.kind) {
    case 'empty':
    case 'no_transmitter':
      return { stage: 'stations', label: t('studio.results.goStations') }
    case 'no_carrier':
      return { stage: 'carriers', label: t('studio.results.goCarriers') }
    case 'invalid':
      return { stage: null, label: t('studio.results.goFix') }
    default:
      return null
  }
})
function goMissing(): void {
  const stage = missingStep.value?.stage
  if (stage) emit('stage', stage)
  else emit('fix')
}
const noResult = computed(() => (studio.view === 'run' ? !d.runId.value : !design.shown.value))
</script>

<template>
  <Sheet v-model:collapsed="collapsed" v-model:size="size" :title="t('studio.results.title')" :icon="BarChart3" :meta="pill" resize="block-start" :min="200" :max="620" testid="results-sheet">
    <template #meta>
      <ClassificationBadge v-if="classification" :result="classification.result" :label="classification.label" compact />
      <span v-if="source" class="rs__source" :title="scopeNote ?? source">{{ source }}<template v-if="studio.view === 'run' && runTime">{{ ' ' }}<bdi dir="ltr" class="num">{{ runTime }}</bdi></template></span>
    </template>
    <template #toolbar>
      <div ref="viewsEl" class="rs__views">
        <Segmented v-model="layout.resultsView" :options="views" :label="t('studio.results.view')" size="sm" testid="results-view" />
      </div>
    </template>

    <div class="rs" :data-view="layout.resultsView">
      <template v-if="resultView">
        <StateBlock v-if="studio.view === 'run' && !d.runId.value" kind="empty" :title="t('studio.results.noRun')" :text="t('studio.results.noRunText')" compact>
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="emit('simulate')">{{ t('studio.results.goSimulate') }}</button>
        </StateBlock>
        <StateBlock
          v-else-if="studio.view === 'design' && noResult"
          :kind="kind === 'invalid' ? 'blocked' : kind === 'checking' || kind === 'running' ? 'loading' : 'empty'"
          :title="stateLine"
          :text="kind === 'not_simulated' ? t('studio.results.notSimulatedText') : null"
          compact
          data-testid="results-empty"
        >
          <button v-if="kind === 'not_simulated'" type="button" class="at-btn at-btn--primary at-btn--sm" @click="emit('simulate')">{{ t('studio.results.goSimulate') }}</button>
          <button v-else-if="missingStep" type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="results-go" @click="goMissing">{{ missingStep.label }}</button>
        </StateBlock>

        <template v-else>
          <div class="rs__lead" data-testid="key-figures" :data-carrier="studio.carrier">
            <div v-if="shownRow" class="rs__carrier">
              <span class="rs__sw" :style="{ background: shownRow.color }" aria-hidden="true" />
              <span class="rs__cname">{{ shownRow.label }}</span>
              <bdi dir="ltr" class="rs__cq">{{ ghz(shownRow.frequency_hz) }} GHz · {{ mhz(shownRow.bandwidth_hz) }} MHz</bdi>
              <span v-if="shownRow.candidate" class="at-tag at-tag--custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
              <span v-if="stale" class="at-tag at-tag--stale">{{ t('studio.results.staleTag') }}</span>
            </div>
            <div v-if="net" class="rs__figures">
              <KeyFigure :label="t('studio.results.coverage')" :value="pct(net.coverage_fraction)" unit="%" :note="criterion(net)" :dim="stale" />
              <KeyFigure :label="t('studio.results.sinrP5')" :value="db(net.sinr_db_p5)" unit="dB" :dim="stale" />
              <KeyFigure :label="t('studio.results.sinrMedian')" :value="db(net.sinr_db_median)" unit="dB" :dim="stale" />
              <KeyFigure :label="t('studio.results.rateP5')" :value="mbps(net.rate_p5_bps)" unit="Mbit/s" :dim="stale" />
              <KeyFigure :label="t('studio.results.rateMedian')" :value="mbps(net.rate_median_bps)" unit="Mbit/s" :dim="stale" />
              <KeyFigure :label="t('studio.results.rate3gppP5')" :value="mbps(net.rate_3gpp_p5_bps)" unit="Mbit/s" size="md" :approx="!!net.rate_3gpp_caveat" :approx-title="t('studio.results.approx')" :note="net.rate_3gpp_caveat ? t('studio.results.nrApprox') : null" :dim="stale" />
            </div>
            <p v-else-if="shownRow" class="at-note">{{ stateText(shownRow) || t('studio.result.checking') }}</p>
            <dl v-if="net" class="rs__shares" :aria-label="t('studio.results.shares')" data-testid="coverage-shares">
              <div v-for="s in shares" :key="s.key" class="rs__share" :data-share="s.key">
                <dt>{{ s.label }}</dt>
                <dd><bdi v-if="s.value" dir="ltr" class="num">{{ s.value }}</bdi><span v-else class="rs__muted">{{ s.text }}</span></dd>
              </div>
            </dl>
            <p v-if="net && floorNote" class="at-note" data-testid="sinr-floor-note">{{ floorNote }}</p>
            <p v-if="stale" class="rs__stale" role="status" data-testid="results-stale">{{ t('studio.result.staleNote') }}</p>
          </div>

          <div v-if="layout.resultsView === 'carriers'" class="rs__scroll">
            <table class="at-table" :class="{ 'at-table--stale': stale }" data-testid="metrics-table">
              <thead>
                <tr>
                  <th scope="col">{{ t('studio.carrier') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.coverage') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.sinrP5') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.sinrMedian') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.rxMedian') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.rateP5') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.rateMedian') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.rate3gppP5') }}</th>
                  <th scope="col" class="num">{{ t('studio.results.interferenceLimited') }}</th>
                  <th scope="col">{{ t('studio.results.transmitting') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in rows" :key="r.id" :class="{ on: studio.carrier === r.id }" tabindex="0" :aria-selected="studio.carrier === r.id" :data-carrier="r.id" @click="studio.carrier = r.id" @keydown.enter.prevent="studio.carrier = r.id" @keydown.space.prevent="studio.carrier = r.id">
                  <td>
                    <span class="rs__tc">
                      <span class="rs__sw" :style="{ background: r.color }" aria-hidden="true" /><bdi dir="ltr" class="num rs__tcq">{{ ghz(r.frequency_hz) }} GHz</bdi><bdi dir="ltr" class="rs__tl">{{ mhz(r.bandwidth_hz) }} MHz</bdi>
                      <span v-if="r.candidate" class="at-tag at-tag--custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
                    </span>
                  </td>
                  <template v-if="r.network">
                    <td class="num rs__strong" data-testid="metric-coverage" :title="criterion(r.network) ?? undefined"><bdi dir="ltr">{{ pct(r.network.coverage_fraction) ?? '—' }} %</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ minus(db(r.network.sinr_db_p5)) }} dB</bdi></td>
                    <td class="num" data-testid="metric-sinr"><bdi dir="ltr">{{ minus(db(r.network.sinr_db_median)) }} dB</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ minus(db(r.network.rx_power_dbm_median)) }} dBm</bdi></td>
                    <td class="num rs__strong" data-testid="metric-rate-p5"><bdi dir="ltr">{{ mbps(r.network.rate_p5_bps) ?? '—' }} Mbit/s</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ mbps(r.network.rate_median_bps) ?? '—' }} Mbit/s</bdi></td>
                    <td class="num"><bdi dir="ltr"><span v-if="r.network.rate_3gpp_caveat" class="rs__approx" :title="t('studio.results.approx')">≈</span>{{ mbps(r.network.rate_3gpp_p5_bps) ?? '—' }} Mbit/s</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ pct(r.network.interference_limited_share) ?? '—' }} %</bdi></td>
                    <td><bdi dir="ltr" class="rs__ids">{{ r.transmitting.join(' ') }}</bdi> <span v-if="stateText(r)" class="rs__st">{{ stateText(r) }}</span></td>
                  </template>
                  <td v-else colspan="9" class="rs__st">{{ stateText(r) }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div v-else-if="layout.resultsView === 'cdf'" class="rs__cdf">
            <StateBlock v-if="!cdfRows.length" kind="empty" :title="t('studio.result.noCdf')" compact class="rs__span" data-testid="cdf-none" />
            <template v-else>
              <figure class="rs__fig" data-testid="cdf-sinr" :data-carriers="cdfRows.length" :data-source="studio.view">
                <figcaption>{{ t('studio.results.cdfSinr') }}<span v-if="studio.view === 'design'" class="rs__axis"> · {{ t('studio.result.cache') }}</span></figcaption>
                <Chart :option="sinrOption" height="240px" export-name="cdf-sinr" :label="t('studio.results.cdfSinr')" />
                <p class="at-note" dir="auto" data-testid="cdf-sinr-rule">{{ sinrRule }}</p>
                <p v-for="n in cdfNotes(sinr)" :key="n.id" class="at-note" data-testid="cdf-sinr-note"><bdi dir="ltr">{{ n.carrier }}</bdi>: {{ n.text }}</p>
              </figure>
              <figure class="rs__fig">
                <figcaption>{{ t('studio.results.cdfRate') }} <span class="rs__axis">{{ t('studio.results.logAxisNote') }}</span></figcaption>
                <Chart :option="rateOption" height="240px" export-name="cdf-rate" :label="t('studio.results.cdfRate')" />
                <p class="at-note" dir="auto">{{ rateRule }}</p>
                <p v-for="n in cdfNotes(rate)" :key="n.id" class="at-note" data-testid="cdf-rate-note"><bdi dir="ltr">{{ n.carrier }}</bdi>: {{ n.text }}</p>
              </figure>
              <p v-if="cdfLoading" class="at-note rs__span" role="status">{{ t('common.loading') }}</p>
            </template>
          </div>

          <div v-else-if="layout.resultsView === 'generations'" class="rs__scroll">
            <StateBlock v-if="!generations.length" kind="empty" :title="t('studio.results.noGenerations')" compact />
            <template v-else>
              <p v-if="stale" class="rs__stale" data-testid="generations-stale">{{ t('studio.result.staleNote') }}</p>
              <table class="at-table" :class="{ 'at-table--stale': stale }" data-testid="generations-table">
                <thead>
                  <tr>
                    <th scope="col">{{ t('studio.results.generation') }}</th>
                    <th scope="col" class="num">{{ t('studio.results.coverage') }}</th>
                    <th scope="col" class="num">{{ t('studio.results.sinrMedian') }}</th>
                    <th scope="col" class="num">{{ t('studio.results.rateP5') }}</th>
                    <th scope="col">{{ studio.view === 'design' ? t('studio.results.servingShareStation') : t('studio.results.servingShare') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="g in generations" :key="g.generation">
                    <td class="rs__strong"><bdi dir="ltr">{{ g.generation.toUpperCase() }}</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ pct(g.coverage) ?? '—' }} %</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ minus(db(g.sinr)) }} dB</bdi></td>
                    <td class="num"><bdi dir="ltr">{{ mbps(g.rate) ?? '—' }} Mbit/s</bdi></td>
                    <td>
                      <span v-for="(share, cid) in g.shares" :key="cid" class="rs__share"><bdi dir="ltr">{{ cid }} {{ pct(share as number) }} %</bdi></span>
                      <span v-if="g.missing.length" class="rs__st rs__st--warn">{{ t('studio.result.notInGeneration', { carriers: ltr(g.missing.join(', ')) }) }}</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </template>
          </div>

          <div v-else class="rs__notes" data-testid="results-notes">
            <section v-if="details" data-testid="carrier-details" :data-carrier="studio.carrier">
              <h3 class="at-sec__title">{{ t('studio.results.details') }}</h3>
              <dl class="at-rows">
                <div><dt>{{ t('studio.results.rxMedian') }}</dt><dd><bdi dir="ltr" class="num">{{ minus(db(details.rxMedian)) }} dBm</bdi></dd></div>
                <div><dt>{{ t('studio.details.rxP5') }}</dt><dd><bdi dir="ltr" class="num">{{ minus(db(details.rxP5)) }} dBm</bdi></dd></div>
                <div><dt>{{ t('studio.details.noise') }}</dt><dd><bdi dir="ltr" class="num">{{ minus(db(details.noise)) }} dBm</bdi></dd></div>
                <div data-testid="detail-unreached"><dt>{{ t('studio.details.unreached') }}</dt><dd><bdi dir="ltr" class="num">{{ pct(details.unreached) ?? '—' }} %</bdi></dd></div>
                <div><dt>{{ t('studio.results.interferenceLimited') }}</dt><dd><bdi dir="ltr" class="num">{{ pct(details.interference) ?? '—' }} %</bdi></dd></div>
                <div v-if="details.sectors !== null"><dt>{{ t('studio.details.sectors') }}</dt><dd class="num">{{ details.sectors }}</dd></div>
                <div v-if="details.traceSeconds !== null"><dt>{{ t('studio.details.traceTime') }}</dt><dd><bdi dir="ltr" class="num">{{ details.traceSeconds.toFixed(0) }} s</bdi></dd></div>
                <div v-if="details.runTraceSeconds !== null"><dt>{{ t('studio.details.runTraceTime') }}</dt><dd><bdi dir="ltr" class="num">{{ details.runTraceSeconds.toFixed(0) }} s</bdi></dd></div>
                <div v-if="details.shares.length"><dt>{{ t('studio.details.servingShare') }}</dt><dd><bdi v-for="x in details.shares" :key="x.id" dir="ltr" class="rs__share">{{ x.id }} {{ pct(x.v) }} %</bdi></dd></div>
              </dl>
              <p v-for="o in details.others" :key="o.carrier" class="at-note at-note--warn" data-testid="other-carrier-note">{{ t('studio.details.otherCarrier', { carrier: carrierName(o.carrier), pct: ltr((o.overlap * 100).toFixed(0)), stations: ltr(o.stations.join(', ')) }) }}</p>
            </section>
            <section v-if="classification">
              <h3 class="at-sec__title">{{ t('studio.results.classification') }}</h3>
              <p class="rs__cls"><ClassificationBadge :result="classification.result" :label="classification.label" /></p>
              <p class="at-note"><bdi dir="ltr">{{ classification.label }}</bdi></p>
              <p v-if="source" class="at-note">{{ studio.view === 'design' && design.shown.value?.source !== 'cache' && design.shown.value?.run_id ? t('studio.result.fromRun', { run: ltr(design.shown.value.run_id) }) : source }}</p>
              <p v-if="scopeNote" class="at-note">{{ scopeNote }}</p>
            </section>
            <section v-if="deviations.length" data-testid="deviations">
              <h3 class="at-sec__title">{{ t('studio.details.deviations', { n: deviations.length }) }}</h3>
              <ul class="rs__list">
                <li v-for="(dev, i) in deviations" :key="i" :dir="dev.recorded ? 'ltr' : undefined">{{ dev.text }}</li>
              </ul>
            </section>
            <section v-if="limitations.length" data-testid="limitations">
              <h3 class="at-sec__title">{{ t('studio.details.limitations') }}</h3>
              <ul class="rs__list">
                <li v-for="(l, i) in limitations" :key="i">{{ l }}</li>
              </ul>
            </section>
          </div>
        </template>
      </template>

      <div v-else-if="layout.resultsView === 'autoplan'" class="rs__tool" data-testid="studio-autoplan">
        <AutoPlan :config="(studio.config as Record<string, unknown> | null) ?? null" :carrier="studio.carrier" @keep="keepPlan" @stage="(id) => emit('stage', id)" />
        <p v-if="planNote" class="at-note at-note--bad" role="alert" data-testid="studio-plan-note">{{ planNote }}</p>
      </div>

      <div v-else-if="layout.resultsView === 'profile'" class="rs__tool" data-testid="studio-profile">
        <div class="rs__profilebar">
          <span class="at-note">{{ t('studio.profile.note') }}</span>
          <span v-if="profileSynthetic" class="at-note at-note--warn">{{ t('studio.profile.synthetic') }}</span>
          <span class="rs__grow" />
          <button v-if="studio.profile" type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="profile-repick" @click="studio.profile = { stationId: studio.profile.stationId, point: null }">{{ t('studio.profile.repick') }}</button>
          <button v-if="studio.profile" type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="profile-close" @click="studio.profile = null">{{ t('studio.profile.close') }}</button>
        </div>
        <StateBlock v-if="!studio.profile" kind="empty" :title="t('studio.profile.empty')" compact />
        <LosProfile
          v-else
          class="rs__profile"
          :area="studio.config?.area ?? null"
          :variant="studio.config?.variant ?? null"
          :station="profileStation"
          :point="studio.profile.point"
          :frequency-hz="profileFrequency"
          :rx-height-m="studio.config?.rx_height_m ?? null"
        />
      </div>

      <div v-else class="rs__tool" data-testid="run-log">
        <StateBlock v-if="!job" kind="empty" :title="t('job.none')" compact />
        <template v-else>
          <p class="rs__jobline">
            <strong :class="`rs__job--${job.state}`">{{ t(`job.${job.state}`) }}</strong>
            <span class="num">{{ t('job.traces', { done: job.done, total: job.total }) }}</span>
            <span v-if="job.evaluating">{{ t('job.evaluating') }}</span>
            <span v-if="job.retries" class="num">{{ t('job.retries', { n: job.retries }) }}</span>
            <span v-if="checkpoint" class="num">{{ t('job.checkpoint', { cached: checkpoint.cached, toTrace: checkpoint.to_trace, committed: checkpoint.traces_committed }) }}</span>
            <span v-if="job.resumed_from" class="rs__muted">{{ t('job.resumedFrom', { id: ltr(job.resumed_from.slice(-12)) }) }}</span>
            <span v-if="job.output_run" class="rs__muted">{{ t('job.output') }}: <bdi dir="ltr">{{ job.output_run }}</bdi></span>
            <bdi dir="ltr" class="rs__muted">{{ job.job_id }}</bdi>
          </p>
          <p v-if="job.error" class="at-note at-note--bad" dir="ltr">{{ job.error }}</p>
          <div v-if="attempts.length" class="rs__scroll">
            <table class="at-table at-table--compact">
              <thead>
                <tr>
                  <th scope="col">{{ t('job.attempts') }}</th>
                  <th scope="col" class="num"><bdi dir="ltr">batch</bdi></th>
                  <th scope="col" class="num"><bdi dir="ltr">jobs</bdi></th>
                  <th scope="col" class="num">{{ t('job.exitCode') }}</th>
                  <th scope="col" class="num"><bdi dir="ltr">s</bdi></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(a, i) in attempts" :key="i">
                  <td>{{ t('job.attempt', { n: a.attempt ?? i + 1 }) }}</td>
                  <td class="num">{{ a.batch ?? '–' }}</td>
                  <td class="num">{{ a.jobs ?? '–' }}</td>
                  <td class="num" :class="a.exit_code === 0 ? 'rs__ok' : 'rs__bad'"><bdi dir="ltr">{{ exitCode(a.exit_code) }}</bdi><span v-if="a.exit_code === 0"> · {{ t('job.committedNote') }}</span></td>
                  <td class="num">{{ a.seconds ?? '–' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <pre class="code rs__log" dir="ltr" :aria-label="t('job.log')" tabindex="0">{{ logText || job.log_tail.join('\n') }}</pre>
        </template>
      </div>
    </div>
  </Sheet>
</template>

<style scoped>
.rs {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 12px 16px 16px;
  container-type: inline-size;
}
.rs__source {
  overflow: hidden;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  text-overflow: ellipsis;
}
.rs__views {
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
  padding-block: 2px;
}
/* every view keeps its full label: the control keeps its own width and the row scrolls when the sheet is narrow */
.rs__views :deep(.seg) {
  inline-size: max-content;
  max-inline-size: none;
}
.rs__views :deep(.seg__opt) {
  flex: none;
}
.rs__lead {
  display: grid;
  gap: 10px;
}
.rs__carrier {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.rs__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
}
.rs__cname {
  font-size: 0.9375rem;
  font-weight: 600;
}
.rs__cq {
  font-size: 0.8125rem;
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
.rs__shares {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 20px;
  margin: 0;
  font-size: 0.8125rem;
}
.rs__share {
  display: flex;
  gap: 6px;
}
.rs__share dt {
  color: rgb(var(--v-theme-ink-2));
}
.rs__share dd {
  margin: 0;
  font-weight: 600;
}
.rs__share .rs__muted {
  font-weight: 400;
}
.rs__stale {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-stale));
}
/* a wide table scrolls inside the sheet: no column is ever cut at the sheet's edge */
.rs__scroll {
  min-inline-size: 0;
  overflow-x: auto;
  overscroll-behavior-inline: contain;
}
.rs__scroll .at-table td {
  white-space: nowrap;
}
/* headings wrap (two lines at most in practice), so the columns take the width of their values */
.rs__scroll .at-table th {
  min-inline-size: 4.5rem;
  white-space: normal;
  vertical-align: bottom;
  line-height: 1.35;
}
.rs__strong {
  font-weight: 600;
}
.rs__tc {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.rs__tcq {
  font-weight: 500;
}
.rs__tl {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.rs__ids {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.rs__st {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-stale));
}
.rs__st--warn {
  color: rgb(var(--v-theme-warning));
}
.rs__approx {
  margin-inline-end: 3px;
  color: rgb(var(--v-theme-warning));
}
.rs__share {
  display: inline-block;
  margin-inline-end: 12px;
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}
.rs__cdf {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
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
  font-size: 0.875rem;
  font-weight: 600;
}
.rs__axis {
  font-size: 0.75rem;
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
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
  min-inline-size: 0;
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
  font-size: 0.8125rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
}
.rs__tool {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-inline-size: 0;
}
.rs__profilebar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
}
.rs__grow {
  flex: 1;
}
.rs__profile {
  min-block-size: 240px;
}
.rs__jobline {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.rs__job--completed {
  color: rgb(var(--v-theme-success));
}
.rs__job--failed,
.rs__job--interrupted {
  color: rgb(var(--v-theme-error));
}
.rs__job--running,
.rs__job--queued,
.rs__job--cancelling {
  color: rgb(var(--v-theme-info));
}
.rs__muted {
  color: rgb(var(--v-theme-ink-3));
}
.rs__ok {
  color: rgb(var(--v-theme-success));
}
.rs__bad {
  color: rgb(var(--v-theme-error));
}
.rs__log {
  max-block-size: 220px;
  overflow: auto;
  padding: 10px 12px;
  border-radius: 8px;
  font-size: 0.75rem;
  line-height: 1.55;
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
}
@container (max-width: 1100px) {
  .rs__figures {
    gap: 12px;
    padding: 10px 12px;
  }
}
@container (max-width: 860px) {
  .rs__figures {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@container (max-width: 640px) {
  .rs__cdf {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
