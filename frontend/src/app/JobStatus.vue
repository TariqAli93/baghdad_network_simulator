<script setup lang="ts">
/**
 * The studio's one job status (Atlas): idle as a quiet ring, a running simulation in the info colour with its real
 * progress (traces done of the total the server reported; "evaluating" while the results are computed, never a
 * counter of its own), queued jobs as a count. The menu lists the recent jobs with their states, cancel and resume.
 */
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

function tone(j: Job): string {
  if (j.state === 'completed') return 'ok'
  if (j.state === 'failed' || j.state === 'interrupted') return 'bad'
  if (j.state === 'running' || j.state === 'cancelling') return 'run'
  return 'idle'
}
</script>

<template>
  <v-menu location="bottom end" :close-on-content-click="false">
    <template #activator="{ props }">
      <button
        v-bind="props"
        type="button"
        class="job"
        :class="{ 'job--running': live }"
        :aria-label="live ? `${t(`job.${live.state}`)}: ${t('job.traces', { done: live.done, total: live.total })}` : t('job.idle')"
        aria-live="polite"
        data-testid="job-status"
      >
        <template v-if="live">
          <LoaderCircle :size="15" class="at-spin" aria-hidden="true" />
          <span class="job__text num">{{ live.state === 'cancelling' ? t('job.cancelling') : live.evaluating ? t('job.evaluating') : t('job.traces', { done: live.done, total: live.total }) }}</span>
          <span class="job__bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(progress * 100)}%` }" /></span>
          <span v-if="queued" class="job__more num">+{{ queued }}</span>
        </template>
        <template v-else-if="queued">
          <Clock :size="15" aria-hidden="true" />
          <span class="job__text">{{ t('job.queuedCount', { n: queued }) }}</span>
        </template>
        <template v-else>
          <CircleCheck v-if="last?.state === 'completed'" :size="15" class="job__ok" aria-hidden="true" />
          <TriangleAlert v-else-if="last && (last.state === 'failed' || last.state === 'interrupted')" :size="15" class="job__bad" aria-hidden="true" />
          <span v-else class="job__ring" aria-hidden="true" />
          <span class="job__text job__text--idle">{{ t('job.idle') }}</span>
        </template>
      </button>
    </template>
    <div class="at-pop job__menu">
      <p class="at-pop__head">{{ live ? t(`job.${live.state}`) : t('shell.job.jobs') }}</p>
      <ul v-if="list.length" class="job__list">
        <li v-for="j in list" :key="j.job_id" class="job__row" :data-state="j.state">
          <div class="job__line">
            <bdi dir="auto" class="job__name">{{ j.experiment?.name ?? j.job_id }}</bdi>
            <span class="job__state" :class="`job__state--${tone(j)}`">
              <LoaderCircle v-if="tone(j) === 'run'" :size="13" class="at-spin" aria-hidden="true" />
              <CircleCheck v-else-if="tone(j) === 'ok'" :size="13" aria-hidden="true" />
              <TriangleAlert v-else-if="tone(j) === 'bad'" :size="13" aria-hidden="true" />
              <CircleSlash v-else :size="13" aria-hidden="true" />
              {{ t(`job.${j.state}`) }}
            </span>
            <v-btn
              v-if="j.state === 'running' || j.state === 'queued'"
              size="x-small"
              variant="text"
              :prepend-icon="Square"
              :title="t('job.cancelHint')"
              :loading="cancel.isPending.value && cancel.variables.value?.jobId === j.job_id"
              @click="cancel.mutate({ jobId: j.job_id })"
            >
              {{ t('job.cancelRunning') }}
            </v-btn>
            <v-btn
              v-else-if="j.resumable"
              size="x-small"
              variant="text"
              :prepend-icon="RotateCcw"
              :title="t('job.resumeHint')"
              :loading="resume.isPending.value && resume.variables.value?.jobId === j.job_id"
              @click="resume.mutate({ jobId: j.job_id })"
            >
              {{ t('job.resume') }}
            </v-btn>
          </div>
          <div class="job__facts">
            <bdi dir="ltr" class="num">{{ j.created_at.slice(0, 19).replace('T', ' ') }}</bdi>
            <span class="num">{{ t('job.traces', { done: j.done, total: j.total }) }}</span>
            <span v-if="j.retries" class="num">{{ t('job.retries', { n: j.retries }) }}</span>
            <span v-if="j.error" class="job__error" :title="j.error" dir="ltr">{{ j.error }}</span>
          </div>
        </li>
      </ul>
      <p v-else class="job__empty">{{ t('shell.job.empty') }}</p>
    </div>
  </v-menu>
</template>

<style scoped>
.job {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  max-inline-size: 300px;
  block-size: 32px;
  padding-inline: 10px;
  border-radius: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  transition: background-color 120ms ease-out;
}
.job:hover,
.job[aria-expanded='true'] {
  background: rgba(var(--v-theme-ink), 0.06);
  color: rgb(var(--v-theme-ink-2));
}
.job--running,
.job--running:hover {
  color: rgb(var(--v-theme-info));
  font-weight: 600;
  background: rgba(var(--v-theme-info), 0.08);
}
.job__ring {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-ink-3));
}
.job__ok {
  color: rgb(var(--v-theme-success));
}
.job__bad {
  color: rgb(var(--v-theme-error));
}
.job__text {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.job__bar {
  flex: none;
  inline-size: 56px;
  block-size: 4px;
  border-radius: 2px;
  overflow: hidden;
  background: rgba(var(--v-theme-info), 0.22);
}
.job__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-info));
  transition: inline-size 300ms ease-out;
}
.job__more {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.job__menu {
  inline-size: 420px;
  max-inline-size: calc(100vw - 24px);
}
.job__list {
  display: grid;
  gap: 2px;
  max-block-size: 360px;
  overflow: auto;
}
.job__row {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 8px;
}
.job__row:hover {
  background: rgba(var(--v-theme-ink), 0.04);
}
.job__line {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8125rem;
}
.job__name {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.job__state {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  font-weight: 600;
}
.job__state--ok {
  color: rgb(var(--v-theme-success));
}
.job__state--bad {
  color: rgb(var(--v-theme-error));
}
.job__state--run {
  color: rgb(var(--v-theme-info));
}
.job__state--idle {
  color: rgb(var(--v-theme-ink-3));
}
.job__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.job__error {
  max-inline-size: 100%;
  overflow: hidden;
  color: rgb(var(--v-theme-error));
  text-overflow: ellipsis;
  white-space: nowrap;
}
.job__empty {
  padding: 6px 10px 10px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
@media (max-width: 1599.98px) {
  .job__text--idle {
    display: none;
  }
}
</style>
