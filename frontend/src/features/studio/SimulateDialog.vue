<script setup lang="ts">
/**
 * Simulate: saves the experiment first when it has unsaved edits (a run records a saved configuration), shows how
 * many traces the run computes and the run's own time estimate (trace status from the backend), and queues the job
 * (POST /jobs). Progress and the finished run arrive through the server's events.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { createJob, getListJobsQueryKey } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { jobRequest, retryAllowance, scheduleIso } from '@/features/studio/actions'
import { useDesign } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import { useStudioStore } from '@/features/studio/store'

const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ started: [job: Job, known: boolean]; failed: [message: string] }>()
const { t } = useI18n()
const studio = useStudioStore()
const design = useDesign()
const life = useLifecycle()
const client = useQueryClient()
const scope = ref<'all' | 'shown'>('all')
const busy = ref(false)

const traces = computed(() => design.traces.value)
const shown = computed(() => design.shownTraces.value)
const counts = computed(() => (scope.value === 'all' ? traces.value?.all : shown.value) ?? null)
const blocked = computed(() => design.errors.value.length > 0)
const carriers = computed(() => (scope.value === 'all' ? studio.selectedCarriers.map((c) => c.id) : studio.carrier ? [studio.carrier] : []))
/** the coverage target the run records (the research baseline's, from the backend): passed with the job */
const target = computed(() => traces.value?.coverage_target ?? null)
const allowance = computed(() => retryAllowance(traces.value?.retry_rate, traces.value?.max_retry_rate))
/** A17: start later (the server keeps it queued until then) */
const later = ref(false)
const startAt = ref('')
const notBefore = computed(() => (later.value ? scheduleIso(startAt.value) : null))

async function start(): Promise<void> {
  if (!studio.config || !carriers.value.length || blocked.value) return
  busy.value = true
  try {
    if (studio.dirty && !(await life.save())) return
    const before = new Set((client.getQueryData<Job[]>(getListJobsQueryKey({ limit: 20 })) ?? []).map((j) => j.job_id))
    const job = await createJob(jobRequest(studio.config.experiment_id, carriers.value, target.value, notBefore.value))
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
  <v-dialog v-model="open" max-width="500">
    <v-card class="tw:border tw:border-line" data-testid="simulate-dialog">
      <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.run.title') }}</div>
      <v-card-text class="tw:grid tw:gap-3 tw:text-sm">
        <p>{{ t('studio.run.confirm', { name: studio.config?.name ?? '' }) }}</p>
        <div>
          <div class="tw:mb-1 tw:text-2xs tw:text-ink-2">{{ t('studio.run.scope') }}</div>
          <v-btn-toggle v-model="scope" mandatory class="tw:w-full">
            <v-btn value="all" class="tw:flex-1">{{ t('studio.run.scopeAll', { n: studio.selectedCarriers.length }) }}</v-btn>
            <v-btn value="shown" class="tw:flex-1" :disabled="!studio.carrier">{{ t('studio.run.scopeShown') }}</v-btn>
          </v-btn-toggle>
        </div>
        <p v-if="counts" class="tw:text-xs" data-testid="simulate-traces" :data-missing="counts.missing">
          {{ counts.missing ? t('studio.run.traces', { missing: counts.missing, cached: counts.cached, jobs: counts.jobs }) : t('studio.run.allCached') }}
        </p>
        <p v-if="counts?.missing && counts.estimate_seconds" class="tw:text-xs tw:text-ink-2">{{ t('studio.run.estimate', { m: (counts.estimate_seconds / 60).toFixed(1) }) }}</p>
        <p v-else-if="counts?.missing" class="tw:text-xs tw:text-ink-3">{{ t('studio.run.noEstimate') }}</p>
        <p v-if="counts?.missing && allowance !== null" class="tw:text-2xs tw:text-ink-3" data-testid="simulate-allowance">{{ t('studio.run.allowance', { pct: allowance }) }}</p>
        <p v-if="target !== null" class="tw:text-2xs tw:text-ink-3" data-testid="simulate-target">{{ t('studio.run.target', { pct: (target * 100).toFixed(0) }) }}</p>
        <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.run.commitNote') }}</p>
        <v-checkbox v-model="later" density="compact" hide-details :label="t('studio.run.later')" data-testid="simulate-later" />
        <template v-if="later">
          <v-text-field v-model="startAt" type="datetime-local" density="compact" hide-details :label="t('studio.run.startAt')" dir="ltr" data-testid="simulate-start-at" />
          <p class="tw:text-2xs tw:text-warn" role="note" data-testid="simulate-awake">{{ t('studio.run.awake') }}</p>
        </template>
        <p v-if="studio.dirty" class="tw:text-xs tw:text-warn">{{ t('studio.run.needsSave') }}</p>
        <p v-if="blocked" class="tw:text-xs tw:text-bad" role="alert">{{ t('studio.run.blocked') }}</p>
      </v-card-text>
      <v-card-actions class="tw:justify-end tw:gap-2 tw:px-4 tw:pb-3">
        <v-btn variant="text" @click="open = false">{{ t('common.cancel') }}</v-btn>
        <v-btn color="primary" :loading="busy" :disabled="blocked || !carriers.length || (later && !notBefore)" data-testid="simulate-start" @click="start">{{ later ? t('studio.run.schedule') : t('studio.run.start') }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
