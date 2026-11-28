<script setup lang="ts">
import { CircleCheck, CircleSlash, Clock, LoaderCircle, RotateCcw, Square, TriangleAlert } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { eventStreamState } from '@/api/events'
import { getListJobsQueryKey, useCancelJob, useListJobs, useResumeJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'

const { t } = useI18n()
const queryClient = useQueryClient()

// Job state from the job table (GET /api/v1/jobs), refreshed by the server's events (src/api/events.ts);
// a slow poll only while the event stream is lost.
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: () => (eventStreamState.value === 'lost' ? 10_000 : false) } })
const list = computed(() => jobs.data.value ?? [])
const live = computed(() => list.value.find((j) => j.state === 'running' || j.state === 'cancelling'))
const queued = computed(() => list.value.filter((j) => j.state === 'queued').length)
const last = computed(() => list.value[0])
const progress = computed(() => (live.value && live.value.total ? live.value.done / live.value.total : 0))

const refresh = () => queryClient.invalidateQueries({ queryKey: getListJobsQueryKey() })
const cancel = useCancelJob({ mutation: { onSettled: refresh } })
const resume = useResumeJob({ mutation: { onSettled: refresh } })

function stateClass(j: Job): string {
  if (j.state === 'completed') return 'tw:text-ok'
  if (j.state === 'failed' || j.state === 'interrupted') return 'tw:text-bad'
  if (j.state === 'running' || j.state === 'cancelling') return 'tw:text-accent'
  return 'tw:text-ink-3'
}
</script>

<template>
  <v-menu location="bottom end" :close-on-content-click="false">
    <template #activator="{ props }">
      <button
        v-bind="props"
        type="button"
        class="job tw:flex tw:h-7 tw:min-w-0 tw:items-center tw:gap-2 tw:rounded-control tw:px-2 tw:text-xs"
        :class="{ 'job--running': live }"
        :aria-label="live ? `${t(`job.${live.state}`)}: ${t('job.traces', { done: live.done, total: live.total })}` : t('job.idle')"
        aria-live="polite"
      >
        <template v-if="live">
          <LoaderCircle :size="14" class="job__spin" />
          <span class="tw:truncate">{{ live.state === 'cancelling' ? t('job.cancelling') : live.evaluating ? t('job.evaluating') : t('job.traces', { done: live.done, total: live.total }) }}</span>
          <span class="job__bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(progress * 100)}%` }" /></span>
          <span v-if="queued" class="num tw:text-2xs tw:text-ink-3">+{{ queued }}</span>
        </template>
        <template v-else-if="queued">
          <Clock :size="14" class="tw:text-ink-2" />
          <span class="tw:truncate">{{ t('job.queuedCount', { n: queued }) }}</span>
        </template>
        <template v-else-if="last">
          <CircleCheck v-if="last.state === 'completed'" :size="14" class="tw:text-ok" />
          <TriangleAlert v-else-if="last.state === 'failed' || last.state === 'interrupted'" :size="14" class="tw:text-bad" />
          <CircleSlash v-else :size="14" class="tw:text-ink-3" />
          <span class="tw:hidden tw:truncate tw:text-ink-2 tw:2xl:inline">{{ t('job.idle') }}</span>
        </template>
        <span v-else class="tw:text-ink-3">{{ t('job.idle') }}</span>
      </button>
    </template>
    <v-card min-width="340" max-width="440" class="tw:border tw:border-line">
      <div class="tw:px-3 tw:pt-2 tw:pb-1 tw:text-xs tw:font-semibold tw:text-ink-2">{{ live ? t(`job.${live.state}`) : t('job.idle') }}</div>
      <ul class="tw:max-h-80 tw:overflow-auto tw:px-1 tw:pb-2">
        <li v-for="j in list" :key="j.job_id" class="tw:rounded-control tw:px-2 tw:py-1.5 tw:hover:bg-surface-variant">
          <div class="tw:flex tw:items-center tw:justify-between tw:gap-2 tw:text-xs">
            <span class="tw:truncate tw:font-medium">{{ j.experiment?.name ?? j.job_id }}</span>
            <span class="tw:flex tw:shrink-0 tw:items-center tw:gap-1">
              <span :class="stateClass(j)">{{ t(`job.${j.state}`) }}</span>
              <v-btn
                v-if="j.state === 'running' || j.state === 'queued'"
                size="x-small"
                variant="text"
                :prepend-icon="Square"
                :title="t('job.cancelHint')"
                :loading="cancel.isPending.value && cancel.variables.value?.jobId === j.job_id"
                @click="cancel.mutate({ jobId: j.job_id })"
              >{{ t('job.cancelRunning') }}</v-btn>
              <v-btn
                v-else-if="j.resumable"
                size="x-small"
                variant="text"
                :prepend-icon="RotateCcw"
                :title="t('job.resumeHint')"
                :loading="resume.isPending.value && resume.variables.value?.jobId === j.job_id"
                @click="resume.mutate({ jobId: j.job_id })"
              >{{ t('job.resume') }}</v-btn>
            </span>
          </div>
          <div class="tw:flex tw:flex-wrap tw:gap-x-3 tw:text-2xs tw:text-ink-3">
            <bdi dir="ltr" class="num mono">{{ j.created_at.slice(0, 19).replace('T', ' ') }}</bdi>
            <span class="num">{{ t('job.traces', { done: j.done, total: j.total }) }}</span>
            <span v-if="j.retries" class="num">{{ t('job.retries', { n: j.retries }) }}</span>
            <span v-if="j.error" class="tw:truncate tw:text-bad" :title="j.error" dir="ltr">{{ j.error }}</span>
          </div>
        </li>
      </ul>
    </v-card>
  </v-menu>
</template>

<style scoped>
.job {
  color: rgb(var(--v-theme-ink-2));
  border: 1px solid transparent;
}
.job:hover {
  border-color: rgb(var(--v-theme-border));
}
.job--running {
  color: rgb(var(--v-theme-primary));
  background: rgb(var(--v-theme-primary) / 0.08);
}
.job__bar {
  inline-size: 56px;
  block-size: 3px;
  border-radius: 2px;
  background: rgb(var(--v-theme-primary) / 0.2);
  overflow: hidden;
}
.job__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-primary));
  transition: inline-size 300ms ease-out;
}
.job__spin {
  animation: spin 1.1s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .job__spin {
    animation: none;
  }
}
</style>
