<script setup lang="ts">
/**
 * Background processes (legacy History): the simulation jobs (GET /api/v1/jobs, refreshed by the server's events)
 * with their state, progress, cancel and log tail, and the background runs of the former Run Simulation page
 * (GET /api/v1/projects/script-runs, bns.app.control). Every state is the server's; nothing is inferred.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getListJobsQueryKey, useCancelJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { getListScriptRunsQueryKey, useCancelScriptRun, useListScriptRuns } from '@/api/generated/projects/projects'
import { stamp } from '@/features/projects/util'

const props = defineProps<{ jobs: Job[] }>()
const { t } = useI18n()
const client = useQueryClient()
const cancelJob = useCancelJob({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListJobsQueryKey() }) } })
const scripts = useListScriptRuns({ query: { refetchInterval: (q) => (q.state.data?.some((r) => r.running) ? 3000 : false) } })
const cancelScript = useCancelScriptRun({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListScriptRunsQueryKey() }) } })

const ACTIVE = new Set(['queued', 'running', 'cancelling'])
const jobs = computed(() => props.jobs.slice(0, 8))
function stateClass(state: string): string {
  if (state === 'completed' || state === 'Completed') return 'tw:text-ok'
  if (['failed', 'interrupted', 'Failed', 'Unreadable'].includes(state)) return 'tw:text-bad'
  if (['running', 'cancelling', 'Running'].includes(state)) return 'tw:text-accent'
  return 'tw:text-ink-3'
}
</script>

<template>
  <div class="tw:grid tw:gap-2 tw:px-4" data-testid="processes">
    <p v-if="!jobs.length && !(scripts.data.value ?? []).length" class="tw:text-xs tw:text-ink-3">{{ t('projects.processes.none') }}</p>
    <article v-for="j in jobs" :key="j.job_id" class="tw:rounded-panel tw:border tw:border-line tw:p-2 tw:text-xs" :data-job="j.job_id" :data-state="j.state">
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1">
        <span class="tw:font-semibold" :class="stateClass(j.state)">{{ t(`job.${j.state}`) }}</span>
        <span dir="auto" class="tw:truncate">{{ (j.experiment as { name?: string }).name ?? '—' }}</span>
        <bdi dir="ltr" class="mono tw:text-2xs tw:text-ink-3">{{ j.carriers.join(' ') }}</bdi>
        <span class="num tw:text-2xs">{{ t('job.traces', { done: j.done, total: j.total }) }}</span>
        <span v-if="j.retries" class="num tw:text-2xs">{{ t('job.retries', { n: j.retries }) }}</span>
        <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.processes.started', { date: stamp(j.started_at ?? j.created_at) }) }}</span>
        <span v-if="j.state === 'queued' && j.not_before" class="tw:text-2xs tw:text-warn" data-testid="process-scheduled">{{ t('projects.processes.scheduled', { date: stamp(j.not_before) }) }}</span>
        <span v-if="j.output_run" class="tw:truncate tw:text-2xs tw:text-ink-3">{{ t('job.output') }}: <bdi dir="ltr" class="mono">{{ j.output_run }}</bdi></span>
        <div class="tw:flex-1" />
        <v-btn v-if="ACTIVE.has(j.state)" size="x-small" variant="outlined" color="error" :disabled="j.state === 'cancelling'" :title="t('job.cancelHint')" data-testid="process-cancel" @click="cancelJob.mutate({ jobId: j.job_id })">
          {{ t('job.cancelRunning') }}
        </v-btn>
      </div>
      <p v-if="j.error" class="tw:mt-1 tw:text-2xs tw:text-bad" dir="ltr">{{ j.error }}</p>
      <details class="tw:mt-1">
        <summary class="tw:cursor-pointer tw:text-2xs tw:text-ink-2">{{ t('job.log') }}</summary>
        <pre class="log mono tw:mt-1 tw:max-h-48 tw:overflow-auto tw:rounded-control tw:bg-surface-sunken tw:p-2 tw:text-2xs" dir="ltr" data-testid="process-log">{{ j.log_tail.join('\n') || '—' }}</pre>
      </details>
    </article>

    <template v-if="(scripts.data.value ?? []).length">
      <h4 class="tw:mt-2 tw:text-2xs tw:font-semibold tw:text-ink-2">{{ t('projects.processes.scripts') }}</h4>
      <article v-for="r in scripts.data.value" :key="r.id" class="tw:rounded-panel tw:border tw:border-line tw:p-2 tw:text-xs" :data-script-run="r.id">
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1">
          <span class="tw:font-semibold" :class="stateClass(r.execution)">{{ t(`projects.processes.execution.${r.execution.toLowerCase()}`) }}</span>
          <bdi dir="ltr" class="mono tw:truncate tw:text-2xs">{{ r.title }}</bdi>
          <span v-if="r.progress" class="num tw:text-2xs">{{ t('job.traces', { done: r.progress[0], total: r.progress[1] }) }}</span>
          <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.processes.started', { date: stamp(r.started_utc) }) }}</span>
          <span v-if="r.output_run" class="tw:truncate tw:text-2xs tw:text-ink-3">{{ t('job.output') }}: <bdi dir="ltr" class="mono">{{ r.output_run }}</bdi></span>
          <div class="tw:flex-1" />
          <v-btn v-if="r.running" size="x-small" variant="outlined" color="error" @click="cancelScript.mutate({ runId: r.id })">{{ t('job.cancelRunning') }}</v-btn>
        </div>
        <p v-if="r.error" class="tw:mt-1 tw:text-2xs tw:text-bad" dir="ltr">{{ r.error }}</p>
        <details class="tw:mt-1">
          <summary class="tw:cursor-pointer tw:text-2xs tw:text-ink-2">{{ t('job.log') }}</summary>
          <pre class="log mono tw:mt-1 tw:max-h-48 tw:overflow-auto tw:rounded-control tw:bg-surface-sunken tw:p-2 tw:text-2xs" dir="ltr">{{ r.log_tail.join('\n') || '—' }}</pre>
        </details>
      </article>
    </template>
  </div>
</template>

<style scoped>
.log {
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
}
</style>
