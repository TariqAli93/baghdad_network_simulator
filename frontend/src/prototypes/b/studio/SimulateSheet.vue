<script setup lang="ts">
/**
 * Stage 4, Simulate: what a run would trace (the backend's trace status: per carrier, cached and missing, the run's
 * own estimate), the values that enter it (radio values are instant: re-evaluated from the cache; resolution,
 * backend and receiver height need ray tracing), the running job's real progress with Cancel, and Simulate itself
 * (saves first when edited; POST /jobs exactly as the production Studio queues it). Values are checked by the
 * backend as they are typed; its messages appear under the field.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { createJob, getListJobsQueryKey, useCancelJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { jobRequest, progressView, retryAllowance } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { issueText } from '@/features/studio/issues'
import { useLifecycle } from '@/features/studio/lifecycle'
import { useStudioStore, type RadioValues } from '@/features/studio/store'
import { ghz } from '@/lib/format'

import EngField from '../ui/EngField.vue'
import IssueList from '../ui/Issues.vue'
import Segmented from '../ui/Segmented.vue'
import StateBlock from '../ui/StateBlock.vue'

const props = defineProps<{ job: Job | null }>()
const asking = defineModel<boolean>('asking', { default: false })
const emit = defineEmits<{ started: [job: Job, known: boolean]; failed: [message: string] }>()
const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const life = useLifecycle()
const client = useQueryClient()
const cancel = useCancelJob({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListJobsQueryKey() }) } })

const c = computed(() => studio.config)
const traces = computed(() => design.traces.value)
const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const carrierRows = computed(() =>
  studio.selectedCarriers.map((x) => {
    const tr = traces.value?.carriers.find((y) => y.carrier_id === x.id)
    return { id: x.id, label: x.label ?? x.id, ghz: ghz(x.frequency_hz), color: colors.value[x.preset] ?? '#888', tr }
  }),
)
const fieldError = (prefix: string) => {
  const e = design.errors.value.find((x) => (x.field ?? '').startsWith(prefix))
  return e ? issueText(t, te, e) : null
}

type RadioKey = keyof RadioValues
const radio: { key: RadioKey; label: string; unit: string; step: number }[] = [
  { key: 'interference_activity', label: 'load', unit: '', step: 0.05 },
  { key: 'coverage_threshold', label: 'threshold', unit: 'dB', step: 1 },
  { key: 'noise_figure_db', label: 'noiseFigure', unit: 'dB', step: 0.5 },
  { key: 'rain_rate_mm_h', label: 'rain', unit: 'mm/h', step: 1 },
]
function setRadio(key: RadioKey, v: number | string): void {
  studio.edit((x) => (x.radio = { ...x.radio, [key]: Number(v) }))
}
function setTop(key: 'rx_height_m' | 'cell_size_m' | 'rays_per_site', v: number | string): void {
  studio.edit((x) => (x[key] = key === 'rays_per_site' ? Math.round(Number(v)) : Number(v)))
}
function setProfile(p: string): void {
  const values = design.validation.value?.profiles?.[p as 'preview' | 'standard']
  studio.edit((x) => {
    x.profile = p
    if (values) {
      x.cell_size_m = values.cell_size_m
      x.rays_per_site = values.rays_per_site
    }
  })
}
const profiles = computed(() => (['preview', 'standard', 'custom'] as const).map((p) => ({ value: p as string, label: t(`studio.settings.profiles.${p}`) })))

// ------------------------------------------------------------------ Simulate (the production SimulateDialog's flow)
const scope = ref<'all' | 'shown'>('all')
const busy = ref(false)
const blocked = computed(() => design.errors.value.length > 0)
const counts = computed(() => (scope.value === 'all' ? traces.value?.all : design.shownTraces.value) ?? null)
const runCarriers = computed(() => (scope.value === 'all' ? studio.selectedCarriers.map((x) => x.id) : studio.carrier ? [studio.carrier] : []))
const allowance = computed(() => retryAllowance(traces.value?.retry_rate, traces.value?.max_retry_rate))
async function start(): Promise<void> {
  if (!studio.config || !runCarriers.value.length || blocked.value) return
  busy.value = true
  try {
    if (studio.dirty && !(await life.save())) return
    const before = new Set((client.getQueryData<Job[]>(getListJobsQueryKey({ limit: 20 })) ?? []).map((j) => j.job_id))
    const job = await createJob(jobRequest(studio.config.experiment_id, runCarriers.value, traces.value?.coverage_target ?? null))
    void client.invalidateQueries({ queryKey: getListJobsQueryKey() })
    asking.value = false
    emit('started', job, before.has(job.job_id))
  } catch (e) {
    emit('failed', e instanceof ApiError ? e.message : String(e))
  } finally {
    busy.value = false
  }
}
const progress = computed(() => (props.job ? progressView(props.job) : null))
const fraction = computed(() => (progress.value?.total ? Math.min(progress.value.done / progress.value.total, 1) : 0))
</script>

<template>
  <div class="sim" data-testid="b-simulate-sheet">
    <StateBlock v-if="!c" kind="loading" :title="t('common.loading')" compact class="b-inset" />
    <template v-else>
      <section v-if="job && progress" class="b-sec sim__job" role="status" aria-live="polite" data-testid="b-run-progress">
        <div class="sim__jobhead">
          <span class="sim__jobstate">{{ job.state === 'queued' ? t('job.queued') : job.state === 'cancelling' ? t('job.cancelling') : progress.evaluating ? t('job.evaluating') : t('job.running') }}</span>
          <span class="b-num">{{ t('job.traces', { done: progress.done, total: progress.total }) }}</span>
          <span class="tw:flex-1" />
          <button type="button" class="b-btn b-btn--danger" :disabled="job.state === 'cancelling' || cancel.isPending.value" :title="t('job.cancelHint')" @click="cancel.mutate({ jobId: job.job_id })">{{ t('job.cancelRunning') }}</button>
        </div>
        <div class="sim__bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(fraction * 100)}%` }" /></div>
        <p v-if="progress.current" class="b-note">{{ t('studio.progress.current', { carrier: progress.current.carrier, station: progress.current.station, sector: progress.current.sector }) }}</p>
        <p class="b-note b-num">{{ t('studio.progress.counts', { cached: progress.cached, toTrace: progress.toTrace, committed: progress.committed, left: progress.left }) }}</p>
      </section>

      <section class="b-sec">
        <h3 class="b-sec__title">{{ t('protoB.simulate.traces') }}</h3>
        <ul class="sim__carriers">
          <li v-for="r in carrierRows" :key="r.id" class="sim__carrier">
            <span class="sim__sw" :style="{ background: r.color }" aria-hidden="true" />
            <span class="sim__clabel">{{ r.label }} <bdi dir="ltr" class="b-num tw:text-ink-3">{{ r.ghz }} GHz</bdi></span>
            <span v-if="!r.tr" class="b-note">…</span>
            <span v-else-if="!r.tr.transmitting" class="b-note b-note--warn">{{ t('studio.result.noTransmitter') }}</span>
            <span v-else-if="r.tr.missing" class="sim__count sim__count--todo b-num">{{ t('protoB.simulate.missing', { missing: r.tr.missing, jobs: r.tr.jobs }) }}</span>
            <span v-else class="sim__count b-num">{{ t('protoB.simulate.cached', { jobs: r.tr.jobs }) }}</span>
          </li>
        </ul>
        <p v-if="traces?.all" class="b-note b-num" data-testid="b-trace-total">
          {{ traces.all.missing ? t('studio.run.traces', { missing: traces.all.missing, cached: traces.all.cached, jobs: traces.all.jobs }) : t('studio.run.allCached') }}
          <template v-if="traces.all.missing && traces.all.estimate_seconds"> · {{ t('studio.result.estimate', { m: (traces.all.estimate_seconds / 60).toFixed(1) }) }}</template>
        </p>
        <p v-if="traces?.expected_trace_seconds" class="b-note">{{ t('studio.settings.perTrace', { s: traces.expected_trace_seconds.toFixed(0), basis: traces.basis ?? '' }) }}</p>
      </section>

      <section class="b-sec">
        <h3 class="b-sec__title">{{ t('studio.settings.radio') }} <span class="b-tag b-tag--instant">{{ t('studio.settings.instant') }}</span></h3>
        <div class="b-grid2">
          <EngField
            v-for="r in radio"
            :key="r.key"
            :model-value="c.radio[r.key]"
            :label="t(`studio.settings.${r.label}`)"
            :unit="r.unit"
            :step="r.step"
            :error="fieldError(`radio.${r.key}`)"
            :testid="`b-radio-${r.key}`"
            @commit="(v) => setRadio(r.key, v)"
          />
        </div>
        <p class="b-note">{{ t('studio.settings.rainNote') }}</p>
      </section>

      <section class="b-sec">
        <h3 class="b-sec__title">{{ t('studio.settings.resolution') }} <span class="b-tag b-tag--trace">{{ t('studio.settings.trace') }}</span></h3>
        <Segmented :model-value="c.profile" :options="profiles" :label="t('studio.settings.profile')" block @update:model-value="setProfile" />
        <p class="b-note">{{ t(`studio.settings.profileStatus.${c.profile === 'custom' ? 'custom' : c.profile}`) }}</p>
        <div class="b-grid2">
          <EngField :model-value="c.cell_size_m" :label="t('studio.settings.cell')" unit="m" :step="1" :disabled="c.profile !== 'custom'" :disabled-reason="t('protoB.simulate.fromProfile')" :error="fieldError('cell_size_m')" @commit="(v) => setTop('cell_size_m', v)" />
          <EngField :model-value="c.rays_per_site" :label="t('studio.settings.rays')" :step="100000" integer :disabled="c.profile !== 'custom'" :disabled-reason="t('protoB.simulate.fromProfile')" :error="fieldError('rays_per_site')" @commit="(v) => setTop('rays_per_site', v)" />
          <EngField :model-value="c.rx_height_m" :label="t('studio.settings.rxHeight')" unit="m" :step="0.5" :error="fieldError('rx_height_m')" testid="b-rx-height" @commit="(v) => setTop('rx_height_m', v)" />
        </div>
        <p v-if="design.validation.value?.profile" class="b-note b-num">{{ t('studio.settings.cells', { n: design.validation.value.profile.outdoor_cells }) }}</p>
        <IssueList :errors="design.errors.value.filter((e) => e.field === 'profile' || e.field === 'backend')" />
      </section>
    </template>

    <v-dialog v-model="asking" max-width="480">
      <div class="b-dialog" data-testid="b-simulate-dialog">
        <h2 class="b-dialog__title">{{ t('studio.run.title') }}</h2>
        <p class="b-dialog__text">{{ t('studio.run.confirm', { name: c?.name ?? '' }) }}</p>
        <Segmented v-model="scope" :options="[{ value: 'all', label: t('studio.run.scopeAll', { n: studio.selectedCarriers.length }) }, { value: 'shown', label: t('studio.run.scopeShown'), disabled: !studio.carrier }]" :label="t('studio.run.scope')" block />
        <p v-if="counts" class="b-dialog__text b-num">{{ counts.missing ? t('studio.run.traces', { missing: counts.missing, cached: counts.cached, jobs: counts.jobs }) : t('studio.run.allCached') }}</p>
        <p v-if="counts?.missing && counts.estimate_seconds" class="b-note">{{ t('studio.run.estimate', { m: (counts.estimate_seconds / 60).toFixed(1) }) }}</p>
        <p v-if="counts?.missing && allowance !== null" class="b-note">{{ t('studio.run.allowance', { pct: allowance }) }}</p>
        <p class="b-note">{{ t('studio.run.commitNote') }}</p>
        <p v-if="studio.dirty" class="b-note b-note--warn">{{ t('studio.run.needsSave') }}</p>
        <p v-if="blocked" class="b-note b-note--bad" role="alert">{{ t('studio.run.blocked') }}</p>
        <div class="b-dialog__actions">
          <button type="button" class="b-btn b-btn--quiet" @click="asking = false">{{ t('common.cancel') }}</button>
          <button type="button" class="b-btn b-btn--primary" :disabled="busy || blocked || !runCarriers.length" data-testid="b-simulate-start" @click="start"><Play :size="15" />{{ t('studio.run.start') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.sim {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
}
.sim__job {
  background: rgba(var(--v-theme-info), 0.06);
}
.sim__jobhead {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
}
.sim__jobstate {
  font-weight: 600;
  color: rgb(var(--v-theme-info));
}
.sim__bar {
  block-size: 4px;
  border-radius: 2px;
  background: rgb(var(--v-theme-border));
  overflow: hidden;
}
.sim__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-info));
}
.sim__carriers {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 6px;
}
.sim__carrier {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
}
.sim__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  flex: none;
}
.sim__clabel {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sim__count {
  font-size: 13px;
  color: rgb(var(--v-theme-success));
  font-weight: 500;
  white-space: nowrap;
}
.sim__count--todo {
  color: rgb(var(--v-theme-stale));
}
</style>
