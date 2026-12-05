<script setup lang="ts">
/**
 * Simulate: saves the experiment first when it has unsaved edits (a run records a saved configuration), shows how many
 * traces the run computes and the run's own time estimate (trace status from the backend), lets it start later (A17:
 * the server keeps it queued until then), and queues the job (POST /jobs). Progress and the finished run arrive through
 * the server's events. Nothing here is a fake counter: every number is the backend's.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { Play } from '@lucide/vue'
import { computed, ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'

import { createJob, getListJobsQueryKey } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Segmented from '@/components/Segmented.vue'
import Toggle from '@/components/Toggle.vue'
import { jobRequest, retryAllowance, runCarriers, scheduleIso } from '@/features/studio/actions'
import { useDesign } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'
import { ltr } from '@/features/studio/text'

const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ started: [job: Job, known: boolean]; failed: [message: string]; go: [stage: 'stations' | 'carriers'] }>()
const { t } = useI18n()
const id = useId()
const studio = useStudioStore()
const ui = useUiStore()
const scopeError = computed(() => {
  const c = studio.config
  if (!c || !ui.projectId || c.area !== ui.activeArea) return t('studio.execution.area')
  const selected = ui.sceneVersions[JSON.stringify([ui.projectId, c.area])]
  return selected && selected !== c.variant ? t('studio.execution.scene') : null
})
const design = useDesign()
const life = useLifecycle()
const client = useQueryClient()
const scope = ref<'all' | 'shown'>('all')
const busy = ref(false)

const traces = computed(() => design.traces.value)
const shown = computed(() => design.shownTraces.value)
const counts = computed(() => (scope.value === 'all' ? traces.value?.all : shown.value) ?? null)
const blocked = computed(() => design.errors.value.length > 0)
const requested = computed(() => (scope.value === 'all' ? studio.selectedCarriers.map((c) => c.id) : studio.carrier ? [studio.carrier] : []))
/** a selected carrier no station transmits on (a mixed network) is not simulated: shown, never sent */
const plan = computed(() => runCarriers(requested.value, design.validation.value?.carriers))
/** the carriers a run leaves out, by name */
const silentNames = computed(() => plan.value.silent.map((id) => studio.selectedCarriers.find((c) => c.id === id)?.label ?? id))
const carriers = computed(() => plan.value.run)
/** the coverage target the run records (the research baseline's, from the backend): passed with the job */
const target = computed(() => traces.value?.coverage_target ?? null)
const allowance = computed(() => retryAllowance(traces.value?.retry_rate, traces.value?.max_retry_rate))
/** A17: start later (the server keeps it queued until then) */
const later = ref(false)
const startAt = ref('')
const notBefore = computed(() => (later.value ? scheduleIso(startAt.value) : null))
const scopes = computed(() => [
  { value: 'all' as const, label: t('studio.run.scopeAll', { n: studio.selectedCarriers.length }) },
  { value: 'shown' as const, label: t('studio.run.scopeShown'), disabled: !studio.carrier, title: studio.carrier ? t('studio.run.scopeShown') : t('studio.reasons.noShownCarrier') },
])
/** the backend's pre-execution resource check of a run of every selected carrier (bns.app.resources) */
const resources = computed(() => traces.value?.resources ?? null)
const gb = (bytes: number | null | undefined) => (bytes == null ? '—' : ltr((bytes / 1024 ** 3).toFixed(1)))
const resourceIssues = computed(() =>
  (resources.value?.issues ?? []).map((i) => {
    const d = i.details as Record<string, number | undefined>
    return { code: i.code, error: i.severity === 'error', text: t(`studio.run.resource.${i.code}`, { need: gb(d.needed_bytes), have: gb(d.total_bytes ?? d.available_bytes ?? d.free_bytes) }) }
  }),
)
/** a refusal applies to the whole selection; a run of the shown carrier only is checked by the server */
const resourceError = computed(() => (scope.value === 'all' ? (resourceIssues.value.find((i) => i.error)?.text ?? null) : null))
const startReason = computed(() => (scopeError.value ? scopeError.value : blocked.value ? t('studio.run.blocked') : !carriers.value.length ? (plan.value.silent.length ? t('studio.result.noTransmitter') : t('studio.reasons.noCarrier')) : resourceError.value ? resourceError.value : later.value && !notBefore.value ? t('studio.run.needsTime') : null))

async function start(): Promise<void> {
  if (!studio.config || !carriers.value.length || startReason.value) return
  const project = ui.projectId
  const experimentId = studio.config.experiment_id
  busy.value = true
  try {
    if (studio.dirty && !(await life.save())) return
    const before = new Set((client.getQueryData<Job[]>(getListJobsQueryKey({ limit: 20 })) ?? []).map((j) => j.job_id))
    if (!studio.config || studio.config.experiment_id !== experimentId || ui.projectId !== project || scopeError.value) return
    const body = { ...jobRequest(experimentId, carriers.value, target.value, notBefore.value),
      project_id: project, area_revision: ui.activeArea, scene_version: studio.config.variant }
    const job = await createJob(body)
    void client.invalidateQueries({ queryKey: getListJobsQueryKey() })
    open.value = false
    emit('started', job, before.has(job.job_id))
  } catch (e) {
    emit('failed', e instanceof ApiError ? e.message : String(e))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="520" scrollable>
    <div class="at-dialog sd" role="dialog" :aria-labelledby="`${id}-title`" data-testid="simulate-dialog">
      <h2 :id="`${id}-title`" class="at-dialog__title">{{ t('studio.run.title') }}</h2>
      <p class="at-dialog__text">{{ t('studio.run.confirm', { name: studio.config?.name ?? '' }) }}</p>
      <p class="at-note"><bdi>{{ studio.config?.area }} / {{ studio.config?.variant }}</bdi></p>
      <p class="at-note">{{ t('studio.execution.snapshot') }}</p>
      <div class="sd__group">
        <p class="sd__label">{{ t('studio.run.scope') }}</p>
        <Segmented v-model="scope" :options="scopes" :label="t('studio.run.scope')" block testid="simulate-scope" />
        <div v-if="plan.silent.length" class="at-callout at-callout--warn sd__silent" role="status" data-testid="simulate-silent">
          <p>{{ t('studio.guide.silent', { carriers: silentNames.join(', '), n: silentNames.length }) }}</p>
          <div class="sd__silent-actions">
            <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="simulate-silent-stations" @click="emit('go', 'stations')">{{ t('studio.guide.goTo', { stage: t('studio.stage.stations') }) }}</button>
            <button type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="simulate-silent-carriers" @click="emit('go', 'carriers')">{{ t('studio.guide.goTo', { stage: t('studio.stage.carriers') }) }}</button>
          </div>
        </div>
      </div>
      <div class="sd__facts">
        <p v-if="counts" class="sd__strong num" data-testid="simulate-traces" :data-missing="counts.missing">
          {{ counts.missing ? t('studio.run.traces', { missing: counts.missing, cached: counts.cached, jobs: counts.jobs }) : t('studio.run.allCached') }}
        </p>
        <p v-else class="at-note" role="status">{{ t('studio.result.checking') }}</p>
        <p v-if="counts?.missing && counts.estimate_seconds" class="sd__text">{{ t('studio.run.estimate', { m: ltr((counts.estimate_seconds / 60).toFixed(1)) }) }}</p>
        <p v-else-if="counts?.missing" class="at-note">{{ t('studio.run.noEstimate') }}</p>
        <p v-if="counts?.missing && allowance !== null" class="at-note" data-testid="simulate-allowance">{{ t('studio.run.allowance', { pct: ltr(allowance) }) }}</p>
        <p v-if="target !== null" class="at-note" data-testid="simulate-target">{{ t('studio.run.target', { pct: ltr((target * 100).toFixed(0)) }) }}</p>
        <p v-if="resources" class="at-note" data-testid="simulate-resources">
          {{ t('studio.run.resources', { memory: gb(resources.memory_bytes), total: gb(resources.machine.memory_total_bytes), disk: gb(resources.disk_bytes), free: gb(resources.machine.disk_free_bytes) }) }}
        </p>
        <p v-for="i in resourceIssues" :key="i.code" class="at-note" :class="i.error ? 'at-note--bad' : 'at-note--warn'" :role="i.error ? 'alert' : undefined" :data-testid="`simulate-resource-${i.code}`">{{ i.text }}</p>
        <p class="at-note">{{ t('studio.run.commitNote') }}</p>
      </div>
      <div class="sd__group">
        <Toggle v-model="later" :label="t('studio.run.later')" show-label testid="simulate-later" />
        <template v-if="later">
          <label :for="`${id}-at`" class="sd__label">{{ t('studio.run.startAt') }}</label>
          <input :id="`${id}-at`" :value="startAt" type="datetime-local" class="sd__input" dir="ltr" data-testid="simulate-start-at" @input="startAt = ($event.target as HTMLInputElement).value" />
          <p class="at-callout at-callout--warn" role="note" data-testid="simulate-awake">{{ t('studio.run.awake') }}</p>
        </template>
      </div>
      <p v-if="studio.dirty" class="at-note at-note--warn">{{ t('studio.run.needsSave') }}</p>
      <p v-if="blocked" class="at-note at-note--bad" role="alert">{{ t('studio.run.blocked') }}</p>
      <div class="at-dialog__actions">
        <button type="button" class="at-btn at-btn--quiet" @click="open = false">{{ t('common.cancel') }}</button>
        <button type="button" class="at-btn at-btn--primary" :disabled="busy || !!startReason" :title="startReason ?? undefined" data-testid="simulate-start" @click="start">
          <span v-if="busy" class="sd__spin at-spin" aria-hidden="true" /><Play v-else :size="15" aria-hidden="true" />{{ later ? t('studio.run.schedule') : t('studio.run.start') }}
        </button>
      </div>
      <p v-if="startReason" class="at-note sd__reason">{{ startReason }}</p>
    </div>
  </v-dialog>
</template>

<style scoped>
.sd__silent {
  display: grid;
  gap: 8px;
}
.sd__silent p {
  margin: 0;
}
.sd__silent-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.sd {
  max-block-size: calc(100dvh - 48px);
  overflow: auto;
}
.sd__group {
  display: grid;
  gap: 6px;
}
.sd__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.sd__facts {
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.sd__strong {
  font-size: 0.875rem;
  font-weight: 600;
}
.sd__text {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.sd__input {
  block-size: 34px;
  padding-inline: 10px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
  color-scheme: light dark;
}
.sd__input:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
  outline: none;
}
.sd__spin {
  display: inline-block;
  inline-size: 14px;
  block-size: 14px;
  border: 2px solid currentColor;
  border-inline-end-color: transparent;
  border-radius: 50%;
}
.sd__reason {
  text-align: end;
}
</style>
