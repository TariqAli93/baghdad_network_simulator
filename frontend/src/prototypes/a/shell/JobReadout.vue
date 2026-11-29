<script setup lang="ts">
/**
 * The job readout of the Run group: the running simulation's real progress (traces done of total, from the job table
 * refreshed by the server's events), queued jobs, or the last job's outcome; the menu lists the recent jobs with
 * Cancel and Resume (the job API). Every number is the job's own.
 */
import { CircleCheck, CircleSlash, Clock, RotateCcw, Square, TriangleAlert } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { eventStreamState } from '@/api/events'
import { getListJobsQueryKey, useCancelJob, useListJobs, useResumeJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'

const { t } = useI18n()
const client = useQueryClient()
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: () => (eventStreamState.value === 'lost' ? 10_000 : false) } })
const list = computed(() => jobs.data.value ?? [])
const live = computed(() => list.value.find((j) => j.state === 'running' || j.state === 'cancelling'))
const queued = computed(() => list.value.filter((j) => j.state === 'queued').length)
const last = computed(() => list.value[0])
const progress = computed(() => (live.value && live.value.total ? live.value.done / live.value.total : 0))
const refresh = () => client.invalidateQueries({ queryKey: getListJobsQueryKey() })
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
    <template #activator="{ props: menu }">
      <button v-bind="menu" type="button" class="jr" :class="{ 'jr--live': live }" :aria-label="live ? `${t(`job.${live.state}`)}: ${t('job.traces', { done: live.done, total: live.total })}` : t('job.idle')" aria-live="polite" data-testid="job-readout">
        <template v-if="live">
          <span class="jr__bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(progress * 100)}%` }" /></span>
          <bdi dir="ltr" class="q">{{ live.done }}/{{ live.total }}</bdi>
          <span class="jr__txt">{{ live.state === 'cancelling' ? t('job.cancelling') : live.evaluating ? t('job.evaluating') : t('job.running') }}</span>
          <span v-if="queued" class="q jr__muted">+{{ queued }}</span>
        </template>
        <template v-else-if="queued">
          <Clock :size="14" />
          <span class="jr__txt">{{ t('job.queuedCount', { n: queued }) }}</span>
        </template>
        <template v-else-if="last">
          <CircleCheck v-if="last.state === 'completed'" :size="14" class="jr__ok" />
          <TriangleAlert v-else-if="last.state === 'failed' || last.state === 'interrupted'" :size="14" class="jr__bad" />
          <CircleSlash v-else :size="14" />
          <span class="jr__txt">{{ t('job.idle') }}</span>
        </template>
        <span v-else class="jr__txt">{{ t('job.idle') }}</span>
      </button>
    </template>
    <div class="ia jrm">
      <div class="legend jrm__head">{{ t('protoA.job.recent') }}</div>
      <ul class="jrm__list">
        <li v-for="j in list" :key="j.job_id" class="jrm__item">
          <div class="jrm__line">
            <span class="jrm__name">{{ j.experiment?.name ?? j.job_id }}</span>
            <span class="jrm__state" :class="`jrm__state--${tone(j)}`">{{ t(`job.${j.state}`) }}</span>
            <button v-if="j.state === 'running' || j.state === 'queued'" type="button" class="btn btn--sm btn--ghost" :title="t('job.cancelHint')" @click="cancel.mutate({ jobId: j.job_id })"><Square :size="12" />{{ t('job.cancelRunning') }}</button>
            <button v-else-if="j.resumable" type="button" class="btn btn--sm btn--ghost" :title="t('job.resumeHint')" @click="resume.mutate({ jobId: j.job_id })"><RotateCcw :size="12" />{{ t('job.resume') }}</button>
          </div>
          <div class="jrm__meta">
            <bdi dir="ltr" class="q">{{ j.created_at.slice(0, 16).replace('T', ' ') }}</bdi>
            <span>{{ t('job.traces', { done: j.done, total: j.total }) }}</span>
            <span v-if="j.retries">{{ t('job.retries', { n: j.retries }) }}</span>
          </div>
          <p v-if="j.error" class="jrm__err" dir="ltr">{{ j.error }}</p>
        </li>
        <li v-if="!list.length" class="caption jrm__item">{{ t('job.idle') }}</li>
      </ul>
    </div>
  </v-menu>
</template>

<style scoped>
.jr {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 28px;
  padding-inline: 8px;
  border-radius: 2px;
  border: 1px solid transparent;
  color: rgb(var(--v-theme-ink-2));
  font-size: var(--ia-fs-caption);
  white-space: nowrap;
}
.jr:hover {
  border-color: rgb(var(--v-theme-border-strong));
}
.jr--live {
  color: rgb(var(--v-theme-primary));
  border-color: color-mix(in srgb, rgb(var(--v-theme-primary)) 50%, transparent);
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 8%, transparent);
}
.jr__bar {
  inline-size: 56px;
  block-size: 4px;
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 20%, transparent);
  overflow: hidden;
}
.jr__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-primary));
}
.jr__ok {
  color: rgb(var(--v-theme-success));
}
.jr__bad {
  color: rgb(var(--v-theme-error));
}
.jr__muted {
  color: rgb(var(--v-theme-ink-3));
}
.jrm {
  min-inline-size: 340px;
  max-inline-size: 440px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface-bright));
}
.jrm__head {
  padding: 8px 10px 4px;
}
.jrm__list {
  max-block-size: 320px;
  overflow: auto;
  padding-block-end: 4px;
}
.jrm__item {
  padding: 5px 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.jrm__line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.jrm__name {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.jrm__state--ok {
  color: rgb(var(--v-theme-success));
}
.jrm__state--bad {
  color: rgb(var(--v-theme-error));
}
.jrm__state--run {
  color: rgb(var(--v-theme-primary));
}
.jrm__state--idle {
  color: rgb(var(--v-theme-ink-3));
}
.jrm__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.jrm__err {
  color: rgb(var(--v-theme-error));
  font-size: var(--ia-fs-caption);
}
</style>
