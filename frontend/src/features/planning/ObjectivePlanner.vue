<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { request } from '@/api/http'
import { clone, signature, useStudioStore, type StationRecord } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

interface Metrics { coverage: number; sinr_p5_db: number | null; rate_median_bps: number; outdoor_cells: number }
interface Proposal { selected: string[]; stations: StationRecord[]; estimated: Metrics; full: Metrics; violations: string[] }
interface Answer { proposals: Proposal[]; evaluations: number; full_evaluations: number; excluded: { station: string; reasons: string[] }[]; constraints_note: string }
const { t } = useI18n()
const studio = useStudioStore()
const ui = useUiStore()
const opened = ref(false)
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
const carrierIds = ref<string[]>([])
const weights = ref([1, 1, 1])
const result = ref<Answer | null>(null)
const resultKey = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const active = ref<{ project: string; token: string } | null>(null)
const key = computed(() => studio.config ? signature(studio.config) + ':' + ui.projectId : '')
const valid = computed(() => !!ui.projectId && !!studio.config && spacing.value !== null && spacing.value >= 0
  && target.value !== null && target.value > 0 && target.value <= 1 && minSites.value >= 1 && maxSites.value >= minSites.value)
watch(key, () => { result.value = null; resultKey.value = ''; void cancel() })
watch(opened, (v) => { if (v) carrierIds.value = studio.carrier ? [studio.carrier] : [] })
async function prepare(): Promise<void> {
  const cfg = studio.config
  const project = ui.projectId
  const before = key.value
  if (!cfg || !project || !carrierIds.value.length || busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const r = await request<{ stations: StationRecord[] }>({ url: '/api/v1/planning/objectives/candidates', method: 'POST',
      data: { project_id: project, config: clone(cfg), carrier_ids: carrierIds.value, limit: limit.value, seed: seed.value } })
    if (key.value !== before) return
    studio.edit((d) => d.stations.push(...r.stations))
    notice.value = t('studio.objective.traceFirst', { n: r.stations.length })
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false }
}
async function run(): Promise<void> {
  const cfg = studio.config
  const project = ui.projectId
  const before = key.value
  if (!cfg || !project || !valid.value || busy.value) return
  busy.value = true; error.value = ''; result.value = null
  const token = globalThis.crypto.randomUUID()
  active.value = { project, token }
  try {
    const out = await request<Answer>({ url: '/api/v1/planning/objectives/search', method: 'POST',
      data: { project_id: project, token, config: clone(cfg), objective: objective.value, min_sites: minSites.value,
        max_sites: maxSites.value, spacing: spacing.value, target: target.value, max_power_dbm: power.value,
        suitable_roofs: suitable.value, budget: budget.value, seed: seed.value, weights: weights.value } })
    if (before !== key.value) return
    result.value = out; resultKey.value = before
  } catch (e) { if (before === key.value) error.value = e instanceof Error ? e.message : String(e) }
  finally { busy.value = false; active.value = null }
}
async function cancel(): Promise<void> {
  const job = active.value
  if (!job) return
  try {
    await request({ url: '/api/v1/planning/objectives/cancel', method: 'POST', params: { project_id: job.project, token: job.token } })
  } catch (e) { error.value = e instanceof Error ? e.message : String(e) }
}
onBeforeUnmount(() => { void cancel() })
function apply(p: Proposal): void {
  if (key.value !== resultKey.value || p.violations.length) return
  studio.edit((d) => { d.stations = clone(p.stations); d.origin = { ...d.origin, objective_planning: { objective: objective.value, seed: seed.value, heuristic: true } } })
}
const percent = (v: number) => (v * 100).toFixed(1) + '%'
</script>

<template>
  <section class="at-sec">
    <h3 class="at-sec__title">{{ t('studio.objective.title') }}</h3>
    <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="opened = true">{{ t('studio.objective.open') }}</button>
    <v-dialog v-model="opened" max-width="680" :persistent="busy">
      <div class="at-dialog objective">
        <h2>{{ t('studio.objective.title') }}</h2>
        <p class="at-note">{{ t('studio.objective.note') }}</p>
        <details>
          <summary>{{ t('studio.objective.candidates') }}</summary>
          <label>{{ t('studio.objective.limit') }}<input v-model.number="limit" type="number" min="1" max="128" /></label>
          <label v-for="c in studio.selectedCarriers" :key="c.id"><span><input v-model="carrierIds" type="checkbox" :value="c.id" /> {{ c.label ?? c.id }}</span></label>
          <button class="at-btn at-btn--secondary" :disabled="busy || !carrierIds.length" @click="prepare">{{ t('studio.objective.prepare') }}</button>
          <p v-if="notice" role="status">{{ notice }}</p>
        </details>
        <fieldset :disabled="busy">
          <label>{{ t('studio.objective.goal') }}<select v-model="objective">
            <option v-for="o in ['coverage','sinr','rate','min_sites','balanced']" :key="o" :value="o">{{ t('studio.objective.' + o) }}</option>
          </select></label>
          <div class="obj-grid">
            <label>{{ t('studio.objective.min') }}<input v-model.number="minSites" type="number" min="1" max="128" /></label>
            <label>{{ t('studio.objective.max') }}<input v-model.number="maxSites" type="number" min="1" max="128" /></label>
            <label>{{ t('studio.objective.spacing') }} (m)<input v-model.number="spacing" type="number" min="0" /></label>
            <label>{{ t('studio.objective.target') }} (0–1)<input v-model.number="target" type="number" min="0.01" max="1" step="0.01" /></label>
            <label>{{ t('studio.objective.power') }} (dBm)<input v-model.number="power" type="number" /></label>
            <label>{{ t('studio.objective.budget') }}<input v-model.number="budget" type="number" min="1" max="2000" /></label>
            <label>{{ t('studio.objective.seed') }}<input v-model.number="seed" type="number" min="0" /></label>
          </div>
          <label><span><input v-model="suitable" type="checkbox" /> {{ t('studio.objective.roofs') }}</span></label>
          <div v-if="objective === 'balanced'" class="obj-grid">
            <label v-for="(label, i) in ['coverage','rate','min_sites']" :key="label">{{ t('studio.objective.'+label) }}<input v-model.number="weights[i]" type="number" min="0" step="0.1" /></label>
          </div>
        </fieldset>
        <div class="obj-actions">
          <button class="at-btn at-btn--primary" :disabled="!valid || busy" @click="run">{{ t('studio.objective.search') }}</button>
          <button v-if="busy && active" class="at-btn at-btn--secondary" @click="cancel">{{ t('studio.objective.cancel') }}</button>
          <button class="at-btn at-btn--quiet" :disabled="busy" @click="opened = false">{{ t('common.cancel') }}</button>
        </div>
        <p v-if="busy" role="status">{{ t('studio.objective.running') }}</p>
        <p v-if="error" role="alert" class="at-note at-note--bad">{{ error }}</p>
        <template v-if="result">
          <p>{{ t('studio.objective.evaluations', { n: result.evaluations, full: result.full_evaluations }) }}</p>
          <p v-if="!result.proposals.length">{{ t('studio.objective.none') }}</p>
          <p v-for="e in result.excluded" :key="e.station">{{ e.station }}: {{ e.reasons.join(', ') }}</p>
          <article v-for="(p, i) in result.proposals" :key="i" class="obj-result">
            <strong>{{ p.selected.join(', ') }}</strong>
            <table><thead><tr><th></th><th>{{ t('studio.objective.estimate') }}</th><th>{{ t('studio.objective.full') }}</th></tr></thead>
              <tbody><tr><td>{{ t('studio.objective.coverage') }}</td><td>{{ percent(p.estimated.coverage) }}</td><td>{{ percent(p.full.coverage) }}</td></tr>
              <tr><td>SINR P5 (dB)</td><td>{{ p.estimated.sinr_p5_db?.toFixed(1) ?? '—' }}</td><td>{{ p.full.sinr_p5_db?.toFixed(1) ?? '—' }}</td></tr>
              <tr><td>{{ t('studio.objective.rate') }} (Mbps)</td><td>{{ (p.estimated.rate_median_bps / 1e6).toFixed(2) }}</td><td>{{ (p.full.rate_median_bps / 1e6).toFixed(2) }}</td></tr></tbody>
            </table>
            <p v-if="p.violations.length" role="alert">{{ p.violations.join(', ') }}</p>
            <button class="at-btn at-btn--secondary" :disabled="!!p.violations.length || key !== resultKey" @click="apply(p)">{{ t('studio.objective.apply') }}</button>
          </article>
        </template>
      </div>
    </v-dialog>
  </section>
</template>
<style scoped>
.objective { display: grid; gap: 12px; max-height: 86vh; overflow: auto; }
.objective label { display: grid; gap: 4px; padding-block: 4px; }
.objective input:not([type=checkbox]), .objective select { width: 100%; border: 1px solid rgb(var(--v-theme-border)); padding: 6px; border-radius: 6px; color: inherit; }
.obj-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
.obj-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.obj-result { display: grid; gap: 8px; padding: 10px; border: 1px solid rgb(var(--v-theme-border)); border-radius: 6px; }
.obj-result td, .obj-result th { padding: 4px; text-align: start; }
</style>
