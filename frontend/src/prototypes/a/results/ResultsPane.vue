<script setup lang="ts">
/**
 * The results bay (below the map): the scientific results of the working design (evaluated by the backend from the
 * path-gain cache, or a saved run's recorded arrays of exactly this design) or of a saved run chosen here, with the
 * classification, every deviation and the limitations beside the figures, never apart from them. Summary: the
 * per-carrier table and the notes; when the bay is tall enough, the SINR and rate CDFs (from the API) below the table.
 * Other tabs: the CDFs at full size, the figures by generation, the line-of-sight profile, automatic planning and the
 * run log. Every number is the backend's (results/rows.ts is the production drawer's logic, unchanged).
 */
import { ChevronDown, PanelBottomClose } from '@lucide/vue'
import { useQueries } from '@tanstack/vue-query'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobEvents, useListJobs } from '@/api/generated/jobs/jobs'
import type { Distribution, JobEventItem } from '@/api/generated/model'
import { api } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import AutoPlan from '@/features/planning/AutoPlan.vue'
import { applyKeptPlan } from '@/features/planning/data'
import LosProfile from '@/features/planning/LosProfile.vue'
import type { KeptPlan } from '@/features/planning/reevaluate'
import { useStudioData } from '@/features/studio/data'
import { runViewReason } from '@/features/studio/reasons'
import { useDesign } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import { db, ghz, mbps, mhz, pct, stamp } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

import { useInstrument, type ResultsTab } from '../context'
import ClassBadge from '../ui/ClassBadge.vue'
import Isolated from '../ui/Isolated.vue'
import Val from '../ui/Val.vue'
import ChartA, { type ChartOption } from './ChartA.vue'
import { useResultRows } from './rows'

const emit = defineEmits<{ fold: [] }>()
const { t } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const ia = useInstrument()
const r = useResultRows()
const tab = ia.resultsTab

/** the saved-run view needs a run of this experiment (production reason, features/studio/reasons.ts) */
const runReason = computed(() => runViewReason(d.viewedRuns.value.length, t))

const tabs: ResultsTab[] = ['summary', 'cdf', 'generations', 'profile', 'autoplan', 'log']

// the bay's own size decides what the summary shows (CDFs below the table when it is tall enough)
const body = ref<HTMLElement | null>(null)
const size = ref({ w: 0, h: 0 })
let observer: ResizeObserver | null = null
onMounted(() => {
  observer = new ResizeObserver(([e]) => e && (size.value = { w: e.contentRect.width, h: e.contentRect.height }))
  if (body.value) observer.observe(body.value)
})
onBeforeUnmount(() => observer?.disconnect())
const tall = computed(() => size.value.h >= 380)
const wide = computed(() => size.value.w >= 1000)

// the line-of-sight profile opens its tab (as in production)
watch(
  () => studio.profile?.stationId ?? null,
  (id) => {
    if (!id) return
    tab.value = 'profile'
    const p = ui.panel('proto-a', 'bottom')
    p.collapsed = false
  },
)
const profileStation = computed(() => {
  const s = studio.stations.find((x) => x.station_id === studio.profile?.stationId)
  return s ? { station_id: s.station_id, x: s.x, y: s.y, antenna_height_m: s.antenna_height_m } : null
})
const profileFrequency = computed(() => d.carriers.value.find((c) => c.id === studio.carrier)?.frequency_hz ?? null)
const profileSynthetic = computed(() => (design.validation.value?.dataset?.synthetic_percent ?? 0) > 0)
const planNote = ref<string | null>(null)
async function keepPlan(plan: KeptPlan): Promise<void> {
  planNote.value = null
  for (let attempt = 0; attempt < 3; attempt++) {
    const sent = studio.config
    if (!sent) return
    const sentKey = JSON.stringify(sent)
    try {
      const applied = await applyKeptPlan(sent as unknown as Record<string, unknown>, plan.patch)
      if (!studio.config || JSON.stringify(studio.config) !== sentKey) continue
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

// ------------------------------------------------------------------ CDFs (bns.app.results.cdf through the API, as in production)
interface CdfRow {
  id: string
  frequency_hz: number
  color: string
  custom: boolean
  url: string
}
const designCdfRows = computed<CdfRow[]>(() => {
  const e = design.current.value
  if (!e) return []
  const others = (e.other_carriers ?? {}) as Record<string, { state: string; evaluation_id?: string }>
  return r.rows.value.flatMap((c) => {
    const id = c.id === e.carrier ? e.evaluation_id : others[c.id]?.state === 'current' ? others[c.id]?.evaluation_id : null
    return id ? [{ id: c.id, frequency_hz: c.frequency_hz, color: c.color, custom: c.custom, url: `/api/v1/experiments/evaluations/${encodeURIComponent(id)}/distributions` }] : []
  })
})
const cdfRows = computed<CdfRow[]>(() =>
  studio.view === 'run'
    ? r.rows.value.map((c) => ({ id: c.id, frequency_hz: c.frequency_hz, color: c.color, custom: c.custom, url: `/api/v1/runs/${encodeURIComponent(d.runId.value)}/distributions/${encodeURIComponent(c.id)}` }))
    : designCdfRows.value,
)
const wantCdf = computed(() => tab.value === 'cdf' || (tab.value === 'summary' && tall.value))
function distributions(metric: string) {
  return useQueries({
    queries: computed(() =>
      !wantCdf.value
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
    grid: { left: 40, right: 10, top: 16, bottom: 30 },
    xAxis: { type: log ? 'log' : 'value', name: unit, nameLocation: 'end', nameGap: 4, scale: true },
    yAxis: { type: 'value', min: 0, max: 1, name: `F · ${share}`, nameTextStyle: { align: 'left' }, splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? v.toFixed(3) : String(v)) },
    series: results.flatMap((x, i) => {
      const c = cdfRows.value[i]
      if (!x.data || !c) return []
      const lineWidth = c.id === studio.carrier ? 2.2 : 1.5
      return [{ type: 'line' as const, name: `${ghz(c.frequency_hz)} GHz`, showSymbol: false, step: 'end' as const, lineStyle: { width: lineWidth, color: c.color, type: c.custom ? ('dashed' as const) : ('solid' as const) }, itemStyle: { color: c.color }, emphasis: { disabled: true }, data: x.data.x.map((v, k) => [v * scale, x.data!.f[k]!]) }]
    }),
  }
}
function shareLabel(results: { data?: Distribution }[]): string {
  return results.every((x) => !x.data || x.data.share_of === 'outdoor') ? t('studio.cdf.shareOutdoor') : t('studio.cdf.shareWithValue')
}
function cdfNotes(results: { data?: Distribution }[]): { id: string; text: string; color: string }[] {
  return results.flatMap((x, i) => {
    const c = cdfRows.value[i]
    const dd = x.data
    if (!c || !dd) return []
    const parts = [t('studio.cdf.cells', { n: dd.denominator, outdoor: dd.outdoor_cells })]
    if (dd.floored) parts.push(t('studio.cdf.floored', { n: dd.floored }))
    if (dd.dropped) parts.push(t('studio.cdf.dropped', { n: dd.dropped }))
    if (!dd.floored && dd.non_finite_cells) parts.push(t('studio.cdf.withoutValue', { n: dd.non_finite_cells }))
    return [{ id: c.id, color: c.color, text: `${ghz(c.frequency_hz)} GHz: ${parts.join(' · ')}` }]
  })
}
const sinrOption = computed(() => cdfOption(sinr.value, 1, 'dB', false, shareLabel(sinr.value)))
const rateOption = computed(() => cdfOption(rate.value, 1e-6, 'Mbit/s', true, shareLabel(rate.value)))
/** under the summary's CDFs: the shown carrier's cells, floored and left out, in the interface language (studio.cdf.*) */
const shownNotes = computed(() =>
  [
    { id: 'sinr', label: t('studio.layers.sinr_db'), note: cdfNotes(sinr.value).find((x) => x.id === studio.carrier) },
    { id: 'rate', label: t('studio.layers.rate_bps'), note: cdfNotes(rate.value).find((x) => x.id === studio.carrier) },
  ].filter((x) => x.note),
)
const cdfLoading = computed(() => [...sinr.value, ...rate.value].some((x) => x.isPending && x.fetchStatus === 'fetching'))
const cdfError = computed(() => [...sinr.value, ...rate.value].find((x) => x.isError)?.error ?? null)

// ------------------------------------------------------------------ the experiment's newest job and its log
const jobs = useListJobs({ limit: 20 })
const job = computed(() => (jobs.data.value ?? []).find((j) => j.experiment?.id === studio.experimentId))
const jobEvents = useListJobEvents(() => job.value?.job_id ?? '', { limit: 1000 }, { query: { enabled: computed(() => tab.value === 'log' && !!job.value) } })
const checkpoint = computed(() => job.value?.checkpoints.at(-1) ?? null)
type Attempt = { batch?: number; jobs?: number; attempt?: number; exit_code?: number; seconds?: number }
const attempts = computed(() => (job.value?.attempts ?? []) as Attempt[])
const exitCode = (c: number | undefined) => (c == null ? '–' : c > 255 ? `0x${c.toString(16).toUpperCase()}` : String(c))
function logLine(e: JobEventItem): string {
  const p = e.payload as { text?: string; from?: string | null; to?: string; reason?: string }
  if (e.type === 'state') return `── ${p.from ?? '·'} → ${p.to}${p.reason ? ` (${p.reason})` : ''}`
  return typeof p.text === 'string' ? p.text : `── ${e.type}`
}
const logText = computed(() => (jobEvents.data.value?.items ?? []).map(logLine).join('\n'))

const currentRun = computed(() => d.viewedRuns.value.find((x) => x.run_id === d.runId.value) ?? null)
const runTitle = (x: { created_utc?: string | null; profile?: string | null; backend?: string | null }) => `${stamp(x.created_utc)} · ${x.profile ?? ''} · ${x.backend ?? ''}`
const notes = computed(() => r.details.value?.others ?? [])
</script>

<template>
  <div class="rp" data-testid="results">
    <header class="rp__head">
      <div class="tabs rp__tabs" role="tablist" :aria-label="t('protoA.results.title')">
        <button v-for="x in tabs" :key="x" type="button" role="tab" class="tab" :aria-selected="tab === x" :data-testid="`tab-${x}`" @click="tab = x">{{ t(`protoA.results.tabs.${x}`) }}</button>
      </div>
      <span class="rp__fill" />
      <ExplainedAction :reason="runReason">
        <div class="seg" role="radiogroup" :aria-label="t('studio.results.from')">
          <button type="button" role="radio" :aria-checked="studio.view === 'design'" data-testid="view-design" @click="studio.view = 'design'">{{ t('studio.result.design') }}</button>
          <button type="button" role="radio" :aria-checked="studio.view === 'run'" :disabled="!!runReason" data-testid="view-run" @click="studio.view = 'run'">{{ t('studio.result.run') }}</button>
        </div>
      </ExplainedAction>
      <v-menu v-if="studio.view === 'run' && d.viewedRuns.value.length" location="bottom end" max-height="360">
        <template #activator="{ props: menu }">
          <button v-bind="menu" type="button" class="rp__run" :title="d.runId.value" data-testid="run-picker">
            <bdi dir="ltr" class="q">{{ currentRun ? runTitle(currentRun) : d.runId.value }}</bdi><ChevronDown :size="13" />
          </button>
        </template>
        <div class="ia pop" role="menu">
          <button v-for="x in d.viewedRuns.value" :key="x.run_id" type="button" role="menuitemradio" :aria-checked="x.run_id === d.runId.value" class="pop__item rp__runitem" @click="studio.runId = x.run_id">
            <span class="pop__mark" aria-hidden="true" />
            <span class="pop__main"><bdi dir="ltr" class="q">{{ runTitle(x) }}</bdi><br /><bdi dir="ltr" class="id rp__runid">{{ x.run_id }}</bdi></span>
          </button>
        </div>
      </v-menu>
      <ClassBadge v-if="r.classification.value" :result="r.classification.value.result" :label="r.classification.value.label" size="sm" />
      <button type="button" class="ibtn ibtn--sm" :aria-label="t('protoA.pane.fold')" :title="`${t('protoA.pane.fold')} (B)`" @click="emit('fold')"><PanelBottomClose :size="14" /></button>
    </header>

    <div ref="body" class="rp__body">
      <!-- summary -->
      <div v-if="tab === 'summary'" class="sum" :class="{ 'sum--wide': wide, 'sum--tall': tall }">
        <div class="sum__table">
          <p v-if="studio.view === 'run' && !d.runId.value" class="rp__empty">{{ t('studio.results.noRun') }}</p>
          <p v-else-if="!r.rows.value.length" class="rp__empty">{{ studio.config ? t('studio.carriers.none') : t('protoA.results.noExperiment') }}</p>
          <table v-else class="tbl mt" :class="{ 'mt--stale': r.stale.value }" data-testid="metrics-table">
            <thead>
              <tr>
                <th>{{ t('studio.carrier') }}</th>
                <th class="n">{{ t('studio.results.coverage') }}</th>
                <th>{{ t('studio.results.criterion') }}</th>
                <th class="n">{{ t('protoA.results.sinrMed') }}</th>
                <th class="n">{{ t('protoA.results.sinrP5') }}</th>
                <th class="n">{{ t('protoA.results.rxMed') }}</th>
                <th class="n">{{ t('protoA.results.rateMed') }}</th>
                <th class="n">{{ t('protoA.results.rateP5') }}</th>
                <th class="n">{{ t('protoA.results.rate3gpp') }}</th>
                <th class="n">{{ t('protoA.results.interf') }}</th>
                <th>{{ t('protoA.results.stations') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="c in r.rows.value"
                :key="c.id"
                class="mt__row"
                :class="{ 'mt__row--on': studio.carrier === c.id }"
                tabindex="0"
                :aria-selected="studio.carrier === c.id"
                :data-carrier="c.id"
                @click="studio.carrier = c.id"
                @keydown.enter.prevent="studio.carrier = c.id"
                @keydown.space.prevent="studio.carrier = c.id"
              >
                <td>
                  <span class="mt__car">
                    <span class="sw" :style="{ background: c.color }" />
                    <Val :value="ghz(c.frequency_hz)" unit="GHz" />
                    <Val class="mt__bw" :value="mhz(c.bandwidth_hz)" unit="MHz" />
                    <span v-if="c.candidate" class="tag tag--custom" :title="t('studio.carriers.candidate6g')">{{ t('studio.results.candidate') }}</span>
                  </span>
                </td>
                <template v-if="c.network">
                  <td class="n mt__key" data-testid="metric-coverage"><Val :value="pct(c.network.coverage_fraction)" unit="%" /></td>
                  <td><bdi dir="ltr" class="q mt__crit">{{ c.network.coverage_definition === 'snr_db' ? 'SINR' : c.network.coverage_definition }} ≥ {{ c.network.coverage_threshold }} dB</bdi></td>
                  <td class="n" data-testid="metric-sinr"><Val :value="db(c.network.sinr_db_median)" unit="dB" /></td>
                  <td class="n"><Val :value="db(c.network.sinr_db_p5)" unit="dB" /></td>
                  <td class="n"><Val :value="db(c.network.rx_power_dbm_median)" unit="dBm" /></td>
                  <td class="n"><Val :value="mbps(c.network.rate_median_bps)" unit="Mbit/s" /></td>
                  <td class="n mt__key" data-testid="metric-rate-p5"><Val :value="mbps(c.network.rate_p5_bps)" unit="Mbit/s" /></td>
                  <td class="n"><span v-if="c.network.rate_3gpp_caveat" class="mt__approx" :title="t('studio.results.approx')">≈</span><Val :value="mbps(c.network.rate_3gpp_p5_bps)" unit="Mbit/s" /></td>
                  <td class="n"><Val :value="pct(c.network.interference_limited_share)" unit="%" /></td>
                  <td><bdi dir="ltr" class="id mt__tx">{{ c.transmitting.join(' ') }}</bdi> <span v-if="r.stateText(c)" class="mt__state">{{ r.stateText(c) }}</span></td>
                </template>
                <td v-else colspan="10" class="mt__state">{{ r.stateText(c) }}</td>
              </tr>
            </tbody>
          </table>
          <dl v-if="r.details.value" class="det" data-testid="carrier-details" :data-carrier="studio.carrier">
            <div><dt>{{ t('studio.details.rxP5') }}</dt><dd><Val :value="db(r.details.value.rxP5)" unit="dBm" /></dd></div>
            <div><dt>{{ t('studio.details.noise') }}</dt><dd><Val :value="db(r.details.value.noise)" unit="dBm" /></dd></div>
            <div data-testid="detail-unreached"><dt>{{ t('studio.details.unreached') }}</dt><dd><Val :value="pct(r.details.value.unreached)" unit="%" /></dd></div>
            <div v-if="r.details.value.sectors !== null"><dt>{{ t('studio.details.sectors') }}</dt><dd><Val :value="r.details.value.sectors" /></dd></div>
            <div v-if="r.details.value.traceSeconds !== null"><dt>{{ t('studio.details.traceTime') }}</dt><dd><Val :value="r.details.value.traceSeconds.toFixed(0)" unit="s" /></dd></div>
            <div v-if="r.details.value.runTraceSeconds !== null"><dt>{{ t('studio.details.runTraceTime') }}</dt><dd><Val :value="r.details.value.runTraceSeconds.toFixed(0)" unit="s" /></dd></div>
            <div v-if="r.details.value.shares.length"><dt>{{ t('studio.details.servingShare') }}</dt><dd><span v-for="x in r.details.value.shares" :key="x.id" class="det__share"><bdi dir="ltr" class="id">{{ x.id }}</bdi> <Val :value="pct(x.v)" unit="%" /></span></dd></div>
          </dl>
          <p v-for="o in notes" :key="o.carrier" class="flag flag--warn" data-testid="other-carrier-note"><Isolated :text="t('studio.details.otherCarrier', { carrier: r.carrierName(o.carrier), pct: (o.overlap * 100).toFixed(0), stations: o.stations.join(', ') })" /></p>
          <p v-if="r.stale.value" class="flag flag--stale">{{ t('studio.result.staleNote') }}</p>
        </div>

        <aside class="sum__notes" :aria-label="t('protoA.results.notes')">
          <div class="legend">{{ t('protoA.results.classification') }}</div>
          <dl v-if="r.classification.value" class="sum__cls" data-testid="classification-dims">
            <div><dt>{{ t('protoA.results.dims.configuration') }}</dt><dd dir="ltr">{{ r.classification.value.configuration }}</dd></div>
            <div><dt>{{ t('protoA.results.dims.dataset') }}</dt><dd dir="ltr">{{ r.classification.value.dataset }}</dd></div>
            <div><dt>{{ t('protoA.results.dims.validation') }}</dt><dd dir="ltr">{{ r.classification.value.validation }}</dd></div>
            <div v-if="r.classification.value.placement"><dt>{{ t('protoA.results.dims.placement') }}</dt><dd dir="ltr">{{ r.classification.value.placement }}</dd></div>
          </dl>
          <p v-else class="caption">{{ t('protoA.results.noClassification') }}</p>
          <p v-if="r.source.value" class="caption">{{ r.source.value }}</p>
          <p v-if="r.scopeNote.value" class="caption">{{ r.scopeNote.value }}</p>
          <template v-if="r.deviations.value.length">
            <div class="legend sum__h" data-testid="deviations">{{ t('studio.details.deviations', { n: r.deviations.value.length }) }}</div>
            <ul class="sum__list">
              <li v-for="(dev, i) in r.deviations.value" :key="i" :dir="dev.recorded ? 'ltr' : undefined"><Isolated :text="dev.text" /></li>
            </ul>
          </template>
          <template v-if="r.limitations.value.length">
            <div class="legend sum__h" data-testid="limitations">{{ t('studio.details.limitations') }}</div>
            <ul class="sum__list">
              <li v-for="(l, i) in r.limitations.value" :key="i"><Isolated :text="l" /></li>
            </ul>
          </template>
          <p v-if="studio.view === 'run'" class="caption sum__h">{{ t('protoA.results.runLimitations') }}</p>
        </aside>

        <div v-if="tall" class="sum__cdf">
          <template v-if="cdfRows.length">
            <figure class="cdf" data-testid="cdf-sinr" :data-carriers="cdfRows.length" :data-source="studio.view">
              <figcaption class="cdf__cap"><span class="legend">{{ t('studio.results.cdfSinr') }}</span></figcaption>
              <ul class="cdf__legend"><li v-for="c in cdfRows" :key="c.id" :class="{ 'cdf__lg--on': c.id === studio.carrier }"><span class="cdf__line" :class="{ 'cdf__line--dash': c.custom }" :style="{ '--lc': c.color }" /><bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }} GHz</bdi></li></ul>
              <ChartA :option="sinrOption" class="cdf__chart" export-name="cdf-sinr" />
            </figure>
            <figure class="cdf">
              <figcaption class="cdf__cap"><span class="legend">{{ t('studio.results.cdfRate') }}</span> <span class="caption">{{ t('protoA.results.logAxis') }}</span></figcaption>
              <ul class="cdf__legend"><li v-for="c in cdfRows" :key="c.id" :class="{ 'cdf__lg--on': c.id === studio.carrier }"><span class="cdf__line" :class="{ 'cdf__line--dash': c.custom }" :style="{ '--lc': c.color }" /><bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }} GHz</bdi></li></ul>
              <ChartA :option="rateOption" class="cdf__chart" export-name="cdf-rate" />
            </figure>
            <p class="caption cdf__foot" data-testid="cdf-notes"><span v-for="x in shownNotes" :key="x.id" class="cdf__fn"><span class="cdf__fk">{{ x.label }}</span> <Isolated :text="x.note!.text" /></span></p>
          </template>
          <p v-else class="rp__empty" data-testid="cdf-none">{{ t('studio.result.noCdf') }}</p>
        </div>
      </div>

      <!-- CDF -->
      <div v-else-if="tab === 'cdf'" class="cdfs">
        <p v-if="!cdfRows.length" class="rp__empty" data-testid="cdf-none">{{ t('studio.result.noCdf') }}</p>
        <p v-else-if="cdfError" class="rp__empty rp__empty--bad" role="alert">{{ t('protoA.results.cdfFailed') }}</p>
        <template v-else>
          <figure v-for="(f, i) in [{ title: t('studio.results.cdfSinr'), option: sinrOption, notes: cdfNotes(sinr), name: 'cdf-sinr' }, { title: t('studio.results.cdfRate'), option: rateOption, notes: cdfNotes(rate), name: 'cdf-rate' }]" :key="i" class="cdf">
            <figcaption class="cdf__cap"><span class="legend">{{ f.title }}</span><span v-if="i === 1" class="caption">{{ t('studio.results.logAxisNote') }}</span><span v-if="studio.view === 'design'" class="caption">· {{ t('studio.result.cache') }}</span></figcaption>
            <ul class="cdf__legend"><li v-for="c in cdfRows" :key="c.id" :class="{ 'cdf__lg--on': c.id === studio.carrier }"><span class="cdf__line" :class="{ 'cdf__line--dash': c.custom }" :style="{ '--lc': c.color }" /><bdi dir="ltr" class="q">{{ ghz(c.frequency_hz) }} GHz</bdi></li></ul>
            <ChartA :option="f.option" class="cdf__chart" :export-name="f.name" />
            <p v-for="n in f.notes" :key="n.id" class="caption cdf__note"><span class="cdf__line" :style="{ '--lc': n.color }" /><span><Isolated :text="n.text" /></span></p>
          </figure>
          <p v-if="cdfLoading" class="caption cdf__loading">{{ t('common.loading') }}</p>
        </template>
      </div>

      <!-- generations -->
      <div v-else-if="tab === 'generations'" class="rp__scroll">
        <p v-if="!r.generations.value.length" class="rp__empty">{{ t('studio.results.noGenerations') }}</p>
        <template v-else>
          <p v-if="r.stale.value" class="flag flag--stale" data-testid="generations-stale">{{ t('studio.result.staleNote') }}</p>
          <table class="tbl mt" :class="{ 'mt--stale': r.stale.value }" data-testid="generations-table">
            <thead>
              <tr>
                <th>{{ t('studio.results.generation') }}</th>
                <th class="n">{{ t('studio.results.coverage') }}</th>
                <th class="n">{{ t('studio.results.sinrMedian') }}</th>
                <th class="n">{{ t('studio.results.rateP5') }}</th>
                <th>{{ studio.view === 'design' ? t('studio.results.servingShareStation') : t('studio.results.servingShare') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="g in r.generations.value" :key="g.generation">
                <td><bdi dir="ltr" class="id mt__gen">{{ g.generation.toUpperCase() }}</bdi></td>
                <td class="n mt__key"><Val :value="pct(g.coverage)" unit="%" /></td>
                <td class="n"><Val :value="db(g.sinr)" unit="dB" /></td>
                <td class="n"><Val :value="mbps(g.rate)" unit="Mbit/s" /></td>
                <td>
                  <span v-for="(share, cid) in g.shares" :key="cid" class="det__share"><bdi dir="ltr" class="id">{{ cid }}</bdi> <Val :value="pct(share as number)" unit="%" /></span>
                  <span v-if="g.missing.length" class="mt__state">{{ t('studio.result.notInGeneration', { carriers: g.missing.join(', ') }) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </template>
      </div>

      <!-- profile -->
      <div v-else-if="tab === 'profile'" class="rp__scroll rp__col" data-testid="studio-profile">
        <div class="rp__bar">
          <span class="caption">{{ t('studio.profile.note') }}</span>
          <span v-if="profileSynthetic" class="caption rp__warn">{{ t('studio.profile.synthetic') }}</span>
          <span class="rp__fill" />
          <button v-if="studio.profile" type="button" class="btn btn--sm btn--ghost" data-testid="profile-repick" @click="studio.profile = { stationId: studio.profile.stationId, point: null }">{{ t('studio.profile.repick') }}</button>
          <button v-if="studio.profile" type="button" class="btn btn--sm btn--ghost" data-testid="profile-close" @click="studio.profile = null">{{ t('studio.profile.close') }}</button>
        </div>
        <p v-if="!studio.profile" class="rp__empty">{{ t('studio.profile.empty') }}</p>
        <LosProfile v-else class="rp__profile" :area="studio.config?.area ?? null" :variant="studio.config?.variant ?? null" :station="profileStation" :point="studio.profile.point" :frequency-hz="profileFrequency" :rx-height-m="studio.config?.rx_height_m ?? null" />
      </div>

      <!-- automatic planning -->
      <div v-else-if="tab === 'autoplan'" class="rp__scroll rp__pad" data-testid="studio-autoplan">
        <AutoPlan :config="(studio.config as Record<string, unknown> | null) ?? null" :carrier="studio.carrier" @keep="keepPlan" />
        <p v-if="planNote" class="flag flag--bad" role="alert" data-testid="studio-plan-note">{{ planNote }}</p>
      </div>

      <!-- log -->
      <div v-else class="rp__scroll rp__pad" data-testid="run-log">
        <p v-if="!job" class="rp__empty">{{ t('job.none') }}</p>
        <template v-else>
          <dl class="det">
            <div><dt>{{ t('protoA.results.state') }}</dt><dd :class="`lg-state lg-state--${job.state}`">{{ t(`job.${job.state}`) }}</dd></div>
            <div><dt>{{ t('protoA.results.traces') }}</dt><dd><bdi dir="ltr" class="q">{{ job.done }}/{{ job.total }}</bdi></dd></div>
            <div v-if="job.retries"><dt>{{ t('protoA.results.retries') }}</dt><dd><Val :value="job.retries" /></dd></div>
            <div v-if="checkpoint"><dt>{{ t('protoA.results.checkpoint') }}</dt><dd>{{ t('job.checkpoint', { cached: checkpoint.cached, toTrace: checkpoint.to_trace, committed: checkpoint.traces_committed }) }}</dd></div>
            <div v-if="job.output_run"><dt>{{ t('job.output') }}</dt><dd><bdi dir="ltr" class="id">{{ job.output_run }}</bdi></dd></div>
            <div><dt>{{ t('protoA.results.job') }}</dt><dd><bdi dir="ltr" class="id">{{ job.job_id }}</bdi></dd></div>
          </dl>
          <p v-if="job.error" class="flag flag--bad" dir="ltr">{{ job.error }}</p>
          <table v-if="attempts.length" class="tbl mt rp__attempts">
            <thead>
              <tr>
                <th>{{ t('job.attempts') }}</th>
                <th class="n"><bdi dir="ltr">batch</bdi></th>
                <th class="n"><bdi dir="ltr">jobs</bdi></th>
                <th class="n">{{ t('job.exitCode') }}</th>
                <th class="n"><bdi dir="ltr">s</bdi></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(a, i) in attempts" :key="i">
                <td>{{ t('job.attempt', { n: a.attempt ?? i + 1 }) }}</td>
                <td class="n"><Val :value="a.batch ?? null" /></td>
                <td class="n"><Val :value="a.jobs ?? null" /></td>
                <td class="n" :class="a.exit_code === 0 ? 'rp__ok' : 'rp__bad'"><bdi dir="ltr" class="q">{{ exitCode(a.exit_code) }}</bdi></td>
                <td class="n"><Val :value="a.seconds ?? null" /></td>
              </tr>
            </tbody>
          </table>
          <pre class="rp__log" dir="ltr" :aria-label="t('job.log')">{{ logText || job.log_tail.join('\n') }}</pre>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.rp {
  display: flex;
  flex-direction: column;
  block-size: 100%;
  min-block-size: 0;
}
.rp__head {
  display: flex;
  align-items: stretch;
  gap: 8px;
  flex: none;
  block-size: 32px;
  padding-inline: 4px 4px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.rp__head > :not(.rp__tabs):not(.rp__fill) {
  align-self: center;
}
.rp__tabs {
  min-inline-size: 0;
  overflow-x: auto;
  scrollbar-width: none;
}
.rp__fill {
  flex: 1;
}
.rp__run {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 26px;
  max-inline-size: 320px;
  padding-inline: 8px 6px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 2px;
  overflow: hidden;
}
.rp__run .q {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ia-fs-caption);
}
.rp__runitem {
  min-block-size: 40px;
}
.rp__runid {
  color: rgb(var(--v-theme-ink-3));
  font-size: 10.5px;
}
.rp__body {
  flex: 1;
  min-block-size: 0;
  overflow: hidden;
}
.rp__scroll {
  block-size: 100%;
  overflow: auto;
}
.rp__col {
  display: flex;
  flex-direction: column;
}
.rp__pad {
  padding: 8px 10px;
}
.rp__empty {
  padding: 14px 12px;
  color: rgb(var(--v-theme-ink-2));
}
.rp__empty--bad {
  color: rgb(var(--v-theme-error));
}
.rp__bar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 30px;
  padding-inline: 10px 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.rp__warn {
  color: rgb(var(--v-theme-warning));
}
.rp__profile {
  flex: 1;
  min-block-size: 220px;
}
.rp__ok {
  color: rgb(var(--v-theme-success));
}
.rp__bad {
  color: rgb(var(--v-theme-error));
}
.rp__attempts {
  inline-size: auto;
  margin-block: 8px;
}
.rp__log {
  margin: 0;
  padding: 8px 10px;
  border-radius: 2px;
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink-2));
  font-family: var(--ia-mono);
  font-size: 11px;
  line-height: 1.5;
  white-space: pre;
  overflow: auto;
}

/* summary: the table and the notes side by side (wide), the CDF pair below when the bay is tall */
.sum {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-auto-rows: max-content;
  block-size: 100%;
  overflow: auto;
}
.sum--wide {
  grid-template-columns: minmax(0, 1fr) minmax(260px, 30%);
  grid-template-rows: minmax(0, 1fr);
  overflow: hidden;
}
.sum--wide.sum--tall {
  grid-template-rows: auto minmax(0, 1fr);
}
.sum__table {
  min-inline-size: 0;
  overflow: auto;
}
.sum--wide .sum__notes {
  grid-row: 1 / -1;
  grid-column: 2;
  border-inline-start: 1px solid rgb(var(--v-theme-border));
  overflow: auto;
}
.sum__notes {
  display: grid;
  align-content: start;
  gap: 6px;
  padding: 10px 12px;
}
.sum__cls {
  display: grid;
  gap: 2px;
}
.sum__cls > div {
  display: grid;
  grid-template-columns: minmax(0, 40fr) minmax(0, 60fr);
  gap: 8px;
  font-size: var(--ia-fs-caption);
  line-height: 1.4;
}
.sum__cls dt {
  color: rgb(var(--v-theme-ink-3));
}
.sum__cls dd {
  color: rgb(var(--v-theme-ink));
  text-align: start;
  unicode-bidi: isolate;
}
.sum__h {
  margin-block-start: 6px;
}
.sum__list {
  display: grid;
  gap: 3px;
  padding-inline-start: 12px;
  list-style: square;
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
  line-height: 1.45;
  text-wrap: pretty;
}
.sum__list li::marker {
  color: rgb(var(--v-theme-ink-3));
}
.sum__cdf {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  grid-template-rows: minmax(0, 1fr) auto;
  gap: 0 12px;
  min-block-size: 0;
  padding: 8px 10px 6px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sum__cdf .cdf__foot {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 2px 18px;
}
.cdf__fk {
  color: rgb(var(--v-theme-ink-2));
  font-weight: 500;
}

.mt th,
.mt td {
  padding-inline: 8px;
}
.mt th:first-child,
.mt td:first-child {
  padding-inline-start: 12px;
}
.mt--stale tbody {
  opacity: 0.55;
}
.mt__row {
  cursor: pointer;
}
.mt__row:hover td {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 3.5%, transparent);
}
.mt__row--on td {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 9%, transparent);
}
.mt__row--on td:first-child {
  box-shadow: inset 2px 0 0 rgb(var(--v-theme-primary));
}
.mt__row--on td:first-child:dir(rtl) {
  box-shadow: inset -2px 0 0 rgb(var(--v-theme-primary));
}
.mt__row:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: -2px;
}
.mt__car {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.mt__bw :deep(.q),
.mt__bw {
  color: rgb(var(--v-theme-ink-3));
}
.mt__key :deep(.q) {
  font-size: 0.923rem;
  font-weight: 600;
}
.mt__crit {
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
}
.mt__approx {
  margin-inline-end: 3px;
  color: rgb(var(--v-theme-warning));
}
.mt__tx {
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
}
.mt__state {
  color: rgb(var(--v-theme-stale));
  font-size: var(--ia-fs-caption);
}
.mt__gen {
  font-weight: 600;
}
.det {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
  padding: 8px 12px;
}
.det > div {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.det dt {
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.det__share {
  margin-inline-end: 10px;
}
.flag {
  margin: 0 12px 6px;
  padding: 4px 8px;
  border-inline-start: 2px solid rgb(var(--c));
  background: color-mix(in srgb, rgb(var(--c)) 7%, transparent);
  font-size: var(--ia-fs-caption);
  line-height: 1.45;
}
.flag--warn {
  --c: var(--v-theme-warning);
}
.flag--stale {
  --c: var(--v-theme-stale);
}
.flag--bad {
  --c: var(--v-theme-error);
}
.lg-state--completed {
  color: rgb(var(--v-theme-success));
}
.lg-state--failed,
.lg-state--interrupted {
  color: rgb(var(--v-theme-error));
}
.lg-state--running,
.lg-state--cancelling {
  color: rgb(var(--v-theme-primary));
}

.cdfs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  block-size: 100%;
  padding: 8px 10px;
  overflow: auto;
}
.cdf {
  display: flex;
  flex-direction: column;
  min-block-size: 0;
}
.cdf__cap {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
}
.cdf__legend {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  margin-block: 2px 0;
  color: rgb(var(--v-theme-ink-2));
}
.cdf__legend li {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.cdf__legend .q {
  font-size: var(--ia-fs-caption);
}
.cdf__lg--on .q {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
}
.cdf__line {
  display: inline-block;
  flex: none;
  inline-size: 14px;
  block-size: 2px;
  background: var(--lc);
}
.cdf__line--dash {
  background: repeating-linear-gradient(90deg, var(--lc) 0 4px, transparent 4px 6px);
}
.cdf__chart {
  flex: 1;
  min-block-size: 120px;
}
.cdf__note {
  display: flex;
  align-items: center;
  gap: 6px;
}
.cdf__loading {
  grid-column: 1 / -1;
}
</style>
