<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Waypoints } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { getListExperimentsQueryKey, saveExperimentAs } from '@/api/generated/experiments/experiments'
import { useProjectExperiments } from '@/features/projects/scope'
import { useI18n } from 'vue-i18n'
import { ApiError, request } from '@/api/http'
import { clone, signature, useStudioStore, type ExperimentConfig, type StationRecord } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

interface Metrics { coverage: number; sinr_p5_db: number | null; rate_median_bps: number; outdoor_cells: number }
interface Proposal { locked_ids: string[]; selected: string[]; stations: StationRecord[]; estimated: Metrics; full: Metrics; violations: string[] }
interface Exclusion { station: string; reasons: string[]; trace_keys?: string[] }
interface Answer { proposals: Proposal[]; evaluations: number; full_evaluations: number; excluded: Exclusion[]; constraints_note: string }
const { t } = useI18n()
const studio = useStudioStore()
const ui = useUiStore()
const qc = useQueryClient()
const experiments = useProjectExperiments()
const locked = ref<string[]>([])
const staged = ref<StationRecord[]>([])
const stagedPositions = ref<{ id: string; lon: number; lat: number }[]>([])
const alternativeName = ref('')
const compareIds = ref<string[]>([])
const comparison = ref<{ comparable: boolean; plans: { id: string; name: string; stations: number; differences: string[]; violations: string[] | null; metrics: Metrics | null; unavailable?: string }[] } | null>(null)
const preview = ref<Proposal | null>(null)
const savedSettings = ref<Record<string, unknown> | null>(null)
let generation = 0
const opened = defineModel<boolean>({ required: true })
const objective = ref('coverage')
const minSites = ref(1)
const maxSites = ref(12)
const spacing = ref<number | null>(null)
const target = ref<number | null>(null)
const power = ref<number | null>(null)
const budget = ref(150)
const seed = ref(42)
const suitable = ref(true)
const limit = ref(24)
const carrierIds = computed(() => studio.selectedCarriers.map(c => c.id))
const phase = ref<"idle" | "preparing" | "tracing" | "searching">("idle")
const traceProgress = ref<{ done: number; total: number; state: string } | null>(null)
const failedTraces = ref<string[]>([])
const traceExclusions = ref<Exclusion[]>([])
type TraceOutcome = { status: 'ready' | 'cancelled' } | { status: 'invalid'; key: string; message: string }
interface TraceJob { job_id: string; state: string; done: number; total: number; error: string | null }
const weights = ref([1, 1, 1])
const result = ref<Answer | null>(null)
const resultKey = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const active = ref<{ project: string; token: string; traceJob?: string } | null>(null)
const key = computed(() => studio.config ? signature(studio.config) + ':' + ui.projectId : '')
const valid = computed(() => !!ui.projectId && !!studio.config && carrierIds.value.length > 0 && carrierIds.value.length <= 12
  && typeof spacing.value === "number" && Number.isFinite(spacing.value) && spacing.value >= 0 && spacing.value <= 2000
  && typeof target.value === "number" && target.value > 0 && target.value <= 1 && Number.isInteger(minSites.value)
  && Number.isInteger(maxSites.value) && minSites.value >= 1 && maxSites.value >= minSites.value && maxSites.value <= 128
  && Number.isInteger(limit.value) && limit.value >= 1 && limit.value <= 128
  && Number.isInteger(budget.value) && budget.value >= 1 && budget.value <= 2000
  && Number.isInteger(seed.value) && seed.value >= 0 && seed.value <= 4294967295)
function discard(): void {
  generation++
  result.value = null; resultKey.value = ''; preview.value = null; staged.value = []; stagedPositions.value = []
  studio.planPreview = []
  failedTraces.value = []; traceExclusions.value = []
}
watch(key, () => { discard(); locked.value = []; comparison.value = null; compareIds.value = []; void cancel() })
watch([limit, seed], () => { if (!busy.value) discard() })
watch(opened, (v) => { if (!v) discard() })
function current(before: string, attempt: number): boolean {
  return key.value === before && attempt === generation
}
async function preparePool(cfg: ExperimentConfig, project: string, before: string, attempt: number): Promise<boolean> {
  phase.value = 'preparing'
  const r = await request<{ stations: StationRecord[]; positions: { id: string; lon: number; lat: number }[] }>({
    url: '/api/v1/planning/objectives/candidates', method: 'POST',
    data: { project_id: project, config: clone(cfg), carrier_ids: [...carrierIds.value], limit: limit.value, seed: seed.value },
  })
  if (!current(before, attempt)) return false
  result.value = null; preview.value = null
  staged.value = r.stations; stagedPositions.value = r.positions
  studio.planPreview = r.positions.map((x) => ({ ...x, kind: 'candidate' as const }))
  notice.value = t('studio.objective.prepared', { n: r.stations.length, total: cfg.stations.length + r.stations.length })
  return true
}
async function prepare(): Promise<void> {
  const cfg = studio.config
  const project = ui.projectId
  if (!cfg || !project || !carrierIds.value.length || busy.value) return
  const before = key.value
  const attempt = ++generation
  busy.value = true; error.value = ''; notice.value = ''
  try { await preparePool(cfg, project, before, attempt) }
  catch (e) { if (current(before, attempt)) error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false; phase.value = 'idle' }
}
async function traceCandidates(e: ApiError, project: string, before: string, attempt: number, token: string, round: number): Promise<TraceOutcome> {
  const config = e.details.trace_config as ExperimentConfig | undefined
  const carriers = e.details.carriers as string[] | undefined
  if (!config || !carriers?.length) throw e
  if (!current(before, attempt)) return { status: 'cancelled' }
  phase.value = 'tracing'
  let job = await request<TraceJob>({ url: '/api/v1/jobs', method: 'POST',
    headers: { 'Idempotency-Key': 'objective-trace-' + token + '-' + round },
    data: { kind: 'workspace_run', trace_only: true, project_id: project, experiment: config,
      area_revision: config.area, scene_version: config.variant, carriers, coverage_target: target.value },
  })
  if (!current(before, attempt)) {
    await request({ url: '/api/v1/jobs/' + job.job_id + '/cancel', method: 'POST' })
    return { status: 'cancelled' }
  }
  active.value = { project, token, traceJob: job.job_id }
  for (;;) {
    if (!current(before, attempt)) return { status: 'cancelled' }
    traceProgress.value = { state: job.state, done: job.done, total: job.total }
    if (job.state === 'completed') return { status: 'ready' }
    if (!['queued', 'running', 'cancelling'].includes(job.state)) {
      // Only the specific numerical validation error emitted by propagation.py is recoverable.
      // Other job failures (engine crashes, cancellation, IO, etc.) remain fatal.
      const message = job.error ?? ''
      const match = job.state === 'failed' && /^Path gain (?:contains NaN or infinite values|must lie between 0 \(no path\) and 1)/.test(message)
        ? /trace key: ([0-9a-f]{64})\./.exec(message) : null
      if (match?.[1]) return { status: 'invalid', key: match[1], message }
      throw new Error(message || t('studio.objective.traceFailed', { state: job.state }))
    }
    await new Promise<void>(resolve => setTimeout(resolve, 1000))
    if (!current(before, attempt)) return { status: 'cancelled' }
    job = await request<TraceJob>({ url: '/api/v1/jobs/' + job.job_id, method: 'GET' })
  }
}
async function run(): Promise<void> {
  const cfg = studio.config
  const project = ui.projectId
  const before = key.value
  const attempt = ++generation
  if (!cfg || !project || !valid.value || busy.value) return
  busy.value = true; error.value = ''; result.value = null; preview.value = null
  const token = globalThis.crypto.randomUUID()
  active.value = { project, token }
  const settings = { objective: objective.value, min_sites: minSites.value, max_sites: maxSites.value,
    spacing: spacing.value, target: target.value, max_power_dbm: power.value === null || String(power.value) === '' ? null : power.value,
    suitable_roofs: suitable.value, budget: budget.value, seed: seed.value, weights: [...weights.value], locked_ids: [...locked.value] }
  try {
    traceProgress.value = null
    failedTraces.value = []; traceExclusions.value = []
    if (!await preparePool(cfg, project, before, attempt)) return
    const payload = { project_id: project, token, config: { ...clone(cfg), stations: [...clone(cfg.stations), ...clone(staged.value)] }, ...settings }
    let round = 0
    let completedForScope = false
    // Every failed trace must exclude a new station or end the search. Bound the loop by the pool.
    const maxRounds = payload.config.stations.length + 1
    while (current(before, attempt)) {
      phase.value = 'searching'
      active.value = { project, token }
      try {
        const out = await request<Answer>({ url: '/api/v1/planning/objectives/search', method: 'POST',
          data: { ...payload, failed_trace_keys: [...failedTraces.value] } })
        if (!current(before, attempt)) return
        traceExclusions.value = out.excluded.filter(x => x.reasons.includes('invalid_path_gain'))
        result.value = out; resultKey.value = before
        savedSettings.value = { ...settings, failed_trace_keys: [...failedTraces.value], excluded: clone(out.excluded) }
        break
      } catch (e) {
        if (!current(before, attempt)) return
        if (!(e instanceof ApiError) || e.code !== 'traces_missing') throw e
        traceExclusions.value = ((e.details.excluded ?? []) as Exclusion[]).filter(x => x.reasons.includes('invalid_path_gain'))
        if (completedForScope || round >= maxRounds) throw e
        const traced = await traceCandidates(e, project, before, attempt, token, ++round)
        if (!current(before, attempt) || traced.status === 'cancelled') return
        if (traced.status === 'invalid') {
          if (failedTraces.value.includes(traced.key)) throw new Error(traced.message)
          failedTraces.value = [...failedTraces.value, traced.key]
          completedForScope = false
        } else completedForScope = true
      }
    }
  } catch (e) { if (current(before, attempt)) error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false; active.value = null; phase.value = 'idle' }
}
async function cancel(): Promise<void> {
  const job = active.value
  if (!job) return
  generation++
  result.value = null; preview.value = null; studio.planPreview = []
  try {
    if (job.traceJob) await request({ url: '/api/v1/jobs/' + job.traceJob + '/cancel', method: 'POST' })
    else await request({ url: '/api/v1/planning/objectives/cancel', method: 'POST', params: { project_id: job.project, token: job.token } })
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
}
onBeforeUnmount(() => { discard(); void cancel() })
function showProposal(p: Proposal): void {
  if (key.value !== resultKey.value) return
  preview.value = p
  studio.planPreview = p.stations.filter((s) => s.enabled).flatMap((s) => {
    const pos = stagedPositions.value.find((x) => x.id === s.station_id)
    const ll = studio.position(s)
    return pos ? [{ ...pos, kind: 'candidate' as const }] : ll ? [{ lon: ll[0], lat: ll[1], id: s.station_id, kind: 'candidate' as const }] : []
  })
}
function proposalConfig(p: Proposal) {
  const cfg = clone(studio.config!)
  cfg.stations = clone(p.stations)
  cfg.origin = { ...cfg.origin, objective_planning: { ...savedSettings.value, heuristic: true, source: 'cached full grid' } }
  return cfg
}
function apply(p: Proposal): void {
  if (key.value !== resultKey.value || p.violations.length || preview.value !== p || busy.value) return
  const cfg = proposalConfig(p)
  studio.edit((d) => { d.stations = cfg.stations; d.origin = cfg.origin })
  discard(); opened.value = false
}
async function saveAlternative(p?: Proposal): Promise<void> {
  const cfg = studio.config
  const project = ui.projectId
  if (!cfg || !project || !alternativeName.value.trim() || busy.value || (p && (key.value !== resultKey.value || p.violations.length))) return
  const copy = p ? proposalConfig(p) : { ...clone(cfg), stations: [...clone(cfg.stations), ...clone(staged.value)] }
  busy.value = true; error.value = ''
  try {
    await saveExperimentAs(cfg.experiment_id, { name: alternativeName.value.trim(), project_id: project, config: copy as never })
    await qc.invalidateQueries({ queryKey: getListExperimentsQueryKey() })
    notice.value = t('studio.hybrid.saved'); alternativeName.value = ''
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
async function comparePlans(): Promise<void> {
  if (!ui.projectId || compareIds.value.length < 2 || busy.value) return
  const before = key.value; const attempt = ++generation
  busy.value = true; error.value = ''; comparison.value = null
  try {
    const out = await request<NonNullable<typeof comparison.value>>({ url: '/api/v1/planning/compare-alternatives', method: 'POST',
      data: { project_id: ui.projectId, experiment_ids: compareIds.value, constraints: valid.value ? { min_sites: minSites.value, max_sites: maxSites.value, spacing: spacing.value, target: target.value, suitable_roofs: suitable.value, max_power_dbm: power.value === null || String(power.value) === '' ? null : power.value } : null } })
    if (key.value === before && attempt === generation) comparison.value = out
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
const percent = (v: number) => (v * 100).toFixed(1) + '%'
</script>

<template>
  <div class="objective-launcher">
    <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="objective-planner-open" @click="opened = true">
      <Waypoints :size="15" aria-hidden="true" />{{ t('studio.objective.open') }}
    </button>
    <v-dialog v-model="opened" max-width="680" :persistent="busy" aria-labelledby="objective-planner-title">
      <div class="at-dialog objective" data-testid="objective-planner-dialog">
        <h2 id="objective-planner-title">{{ t('studio.objective.title') }}</h2>
        <p v-if="!studio.config" class="at-note" role="status">{{ t('studio.objective.noDesign') }}</p>
        <p class="at-note">{{ t('studio.objective.note') }}</p>
        <details>
          <summary>{{ t('studio.hybrid.lock') }}</summary>
          <p class="at-note">{{ t('studio.hybrid.lockNote') }}</p>
          <label v-for="s in studio.stations.filter((x) => x.enabled)" :key="s.station_id"><span><input v-model="locked" type="checkbox" :value="s.station_id" :disabled="busy" /> {{ s.station_id }}</span></label>
        </details>
        <details open>
          <summary>{{ t('studio.objective.candidates') }}</summary>
          <label>{{ t('studio.objective.limit') }}<input v-model.number="limit" type="number" min="1" max="128" :disabled="busy" aria-describedby="objective-limit-help" /><small id="objective-limit-help" class="at-note">{{ t('studio.objective.limitHelp') }}</small></label>
          <p class="at-note">{{ t('studio.objective.carriersNote') }}</p>
          <p v-if="!carrierIds.length" role="alert">{{ t('studio.objective.noCarriers') }}</p>
          <div class="obj-carriers" dir="ltr">
            <span v-for="c in studio.selectedCarriers" :key="c.id" class="at-tag">{{ c.label ?? c.id }}</span>
          </div>
          <button class="at-btn at-btn--secondary" :disabled="busy || !carrierIds.length" @click="prepare">{{ t('studio.objective.prepare') }}</button>
          <p v-if="notice" role="status">{{ notice }}</p>
          <p v-if="staged.length">{{ staged.map((s) => s.station_id + " · " + s.building_id).join(", ") }}</p>
        </details>
        <label>{{ t('studio.hybrid.alternativeName') }}<input v-model="alternativeName" :disabled="busy" /></label>
        <button class="at-btn at-btn--secondary" :disabled="busy || !alternativeName.trim() || !studio.config" @click="saveAlternative()">{{ t('studio.hybrid.saveCandidate') }}</button>
        <fieldset :disabled="busy">
          <label>{{ t('studio.objective.goal') }}<select v-model="objective">
            <option v-for="o in ['coverage','sinr','rate','min_sites','balanced']" :key="o" :value="o">{{ t('studio.objective.' + o) }}</option>
          </select><small class="at-note">{{ t('studio.objective.goalHelp.' + objective) }}</small></label>
          <div class="obj-grid">
            <label>{{ t('studio.objective.min') }}<input v-model.number="minSites" type="number" min="1" max="128" /></label>
            <label>{{ t('studio.objective.max') }}<input v-model.number="maxSites" type="number" min="1" max="128" /></label>
            <label>{{ t('studio.objective.spacing') }} (m)<input v-model.number="spacing" type="number" min="0" max="2000" aria-describedby="objective-spacing-help" /><small id="objective-spacing-help" class="at-note">{{ t('studio.objective.spacingHelp') }}</small></label>
            <label>{{ t('studio.objective.target') }} (0–1)<input v-model.number="target" type="number" min="0.01" max="1" step="0.01" aria-describedby="objective-target-help" /><small id="objective-target-help" class="at-note">{{ t('studio.objective.targetHelp') }}</small></label>
          </div>
          <label><span><input v-model="suitable" type="checkbox" /> {{ t('studio.objective.roofs') }}</span><small class="at-note">{{ t('studio.objective.roofsHelp') }}</small></label>
          <details class="obj-advanced">
            <summary>{{ t('studio.objective.advanced') }}</summary>
            <div class="obj-grid">
              <label>{{ t('studio.objective.power') }} (dBm)<input v-model.number="power" type="number" aria-describedby="objective-power-help" /><small id="objective-power-help" class="at-note">{{ t('studio.objective.powerHelp') }}</small></label>
              <label>{{ t('studio.objective.budget') }}<input v-model.number="budget" type="number" min="1" max="2000" aria-describedby="objective-budget-help" /><small id="objective-budget-help" class="at-note">{{ t('studio.objective.budgetHelp') }}</small></label>
              <label>{{ t('studio.objective.seed') }}<input v-model.number="seed" type="number" min="0" max="4294967295" aria-describedby="objective-seed-help" /><small id="objective-seed-help" class="at-note">{{ t('studio.objective.seedHelp') }}</small></label>
            </div>
          </details>
          <div v-if="objective === 'balanced'" class="obj-grid">
            <label v-for="(label, i) in ['coverageWeight','efficiencyWeight','countWeight']" :key="label">{{ t('studio.objective.'+label) }}<input v-model.number="weights[i]" type="number" min="0" step="0.1" /></label>
          </div>
        </fieldset>
        <p v-if="!valid && !busy" class="at-note">{{ t('studio.objective.requiredSettings') }}</p>
        <div class="obj-actions">
          <button class="at-btn at-btn--primary" :disabled="!valid || busy" @click="run">{{ t('studio.objective.search') }}</button>
          <button v-if="busy && active" class="at-btn at-btn--secondary" @click="cancel">{{ t('studio.objective.cancel') }}</button>
          <button class="at-btn at-btn--quiet" :disabled="busy" @click="opened = false">{{ t('common.cancel') }}</button>
        </div>
        <p v-if="busy" role="status">{{ t(phase === "preparing" ? "studio.objective.preparing" : phase === "tracing" ? "studio.objective.tracing" : "studio.objective.running") }}
          <span v-if="phase === 'tracing' && traceProgress">{{ traceProgress.state }} · {{ traceProgress.done }}/{{ traceProgress.total }}</span>
        </p>
        <div v-if="failedTraces.length" class="at-callout at-callout--warn" role="status" data-testid="objective-trace-exclusions">
          <p>{{ t('studio.objective.invalidTraceNotice', { n: failedTraces.length }) }}</p>
          <p v-if="traceExclusions.length"><bdi>{{ traceExclusions.map(x => x.station).join(', ') }}</bdi></p>
          <p>{{ t('studio.objective.invalidTraceNote') }}</p>
        </div>
        <p v-if="error" role="alert" class="at-note at-note--bad">{{ error }}</p>
        <template v-if="result">
          <p>{{ t('studio.objective.evaluations', { n: result.evaluations, full: result.full_evaluations }) }}</p>
          <p v-if="!result.proposals.length">{{ t('studio.objective.none') }}</p>
          <p v-for="e in result.excluded" :key="e.station">{{ e.station }}: {{ e.reasons.map(reason => t('studio.objective.exclusion.' + reason, reason)).join(' · ') }}</p>
          <article v-for="(p, i) in result.proposals" :key="i" class="obj-result">
            <strong>{{ p.selected.join(', ') }}</strong>
            <table><thead><tr><th></th><th>{{ t('studio.objective.estimate') }}</th><th>{{ t('studio.objective.full') }}</th></tr></thead>
              <tbody><tr><td>{{ t('studio.objective.coverage') }}</td><td>{{ percent(p.estimated.coverage) }}</td><td>{{ percent(p.full.coverage) }}</td></tr>
              <tr><td>{{ t('studio.objective.sinrMetric') }} (dB)</td><td>{{ p.estimated.sinr_p5_db?.toFixed(1) ?? '—' }}</td><td>{{ p.full.sinr_p5_db?.toFixed(1) ?? '—' }}</td></tr>
              <tr><td>{{ t('studio.objective.rateMetric') }} (Mbps)</td><td>{{ (p.estimated.rate_median_bps / 1e6).toFixed(2) }}</td><td>{{ (p.full.rate_median_bps / 1e6).toFixed(2) }}</td></tr></tbody>
            </table>
            <p v-if="p.violations.length" role="alert">{{ p.violations.map(reason => t('studio.objective.exclusion.' + reason, reason)).join(' · ') }}</p>
            <button class="at-btn at-btn--secondary" :disabled="busy || key !== resultKey" @click="showProposal(p)">{{ t('studio.hybrid.preview') }}</button>
            <template v-if="preview === p">
              <p>{{ t('studio.hybrid.lock') }}: {{ p.locked_ids.join(', ') || '—' }}</p>
              <p>{{ t('studio.hybrid.added') }}: {{ p.stations.filter(s => s.enabled && !studio.stations.some(x => x.station_id === s.station_id)).map(s => s.station_id).join(', ') || '—' }}</p>
              <p>{{ t('studio.hybrid.disabled') }}: {{ studio.stations.filter(s => s.enabled && !p.selected.includes(s.station_id)).map(s => s.station_id).join(', ') || '—' }}</p>
              <button class="at-btn at-btn--primary" :disabled="busy || !!p.violations.length || key !== resultKey" @click="apply(p)">{{ t('studio.objective.apply') }}</button>
              <button class="at-btn at-btn--secondary" :disabled="busy || !!p.violations.length || !alternativeName.trim()" @click="saveAlternative(p)">{{ t('studio.hybrid.save') }}</button>
              <button class="at-btn at-btn--quiet" :disabled="busy" @click="discard">{{ t('studio.hybrid.reject') }}</button>
            </template>
          </article>
        </template>
        <details>
          <summary>{{ t('studio.hybrid.compare') }}</summary>
          <p class="at-note">{{ t('studio.hybrid.compareNote') }}</p>
          <label v-for="e in experiments.data.value ?? []" :key="e.experiment_id"><span><input v-model="compareIds" type="checkbox" :value="e.experiment_id" :disabled="busy" /> {{ e.name }} · {{ e.area }} / {{ e.variant }}</span></label>
          <button class="at-btn at-btn--secondary" :disabled="busy || compareIds.length < 2 || compareIds.length > 5" @click="comparePlans">{{ t('studio.hybrid.compare') }}</button>
          <template v-if="comparison">
            <p v-if="!comparison.comparable" role="alert">{{ t('studio.hybrid.incompatible') }}</p>
            <article v-for="row in comparison.plans" :key="row.id" class="obj-result">
              <strong>{{ row.name }} · {{ row.stations }}</strong>
              <p v-if="row.differences.length">{{ row.differences.join(', ') }}</p>
              <p v-if="row.unavailable">{{ row.unavailable }}</p>
              <p v-if="row.metrics">{{ percent(row.metrics.coverage) }} · SINR P5 {{ row.metrics.sinr_p5_db?.toFixed(1) ?? '—' }} dB · {{ (row.metrics.rate_median_bps / 1e6).toFixed(2) }} Mbps</p>
              <p>{{ t('studio.hybrid.constraints') }}: {{ row.violations === null ? '—' : row.violations.join(', ') || '✓' }}</p>
            </article>
          </template>
        </details>
      </div>
    </v-dialog>
  </div>
</template>
<style scoped>
.objective { display: grid; gap: 12px; max-height: 86vh; overflow: auto; }
.objective label { display: grid; gap: 4px; padding-block: 4px; }
.objective input:not([type=checkbox]), .objective select { width: 100%; border: 1px solid rgb(var(--v-theme-border)); padding: 6px; border-radius: 6px; color: inherit; }
.obj-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
.obj-advanced { margin-block: 8px; }
.obj-advanced summary { cursor: pointer; font-weight: 600; }
.objective label small { font-weight: 400; line-height: 1.5; }
.obj-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.obj-carriers { display: flex; flex-wrap: wrap; gap: 6px; }
.obj-result { display: grid; gap: 8px; padding: 10px; border: 1px solid rgb(var(--v-theme-border)); border-radius: 6px; }
.obj-result td, .obj-result th { padding: 4px; text-align: start; }
</style>
