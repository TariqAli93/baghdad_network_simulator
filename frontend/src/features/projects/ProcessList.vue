<script setup lang="ts">
/**
 * Background processes (legacy History): the simulation jobs (GET /api/v1/jobs, refreshed by the server's events)
 * with their state, real progress (the traces the server counts), cancel and log tail, and the background runs of the
 * former Run Simulation page (GET /api/v1/projects/script-runs, bns.app.control). Every state is the server's;
 * nothing is inferred. One row per process on hairlines; the log folds under its row.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ChevronRight, LoaderCircle } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getListJobsQueryKey, useCancelJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { getListScriptRunsQueryKey, useCancelScriptRun, useListScriptRuns } from '@/api/generated/projects/projects'
import StateBlock from '@/components/StateBlock.vue'
import { stamp } from '@/lib/format'

const props = defineProps<{ jobs: Job[] }>()
const { t } = useI18n()
const client = useQueryClient()
const cancelJob = useCancelJob({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListJobsQueryKey() }) } })
const scripts = useListScriptRuns({ query: { refetchInterval: (q) => (q.state.data?.some((r) => r.running) ? 3000 : false) } })
const cancelScript = useCancelScriptRun({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListScriptRunsQueryKey() }) } })

const ACTIVE = new Set(['queued', 'running', 'cancelling'])
const LIVE = new Set(['running', 'cancelling', 'Running'])
const jobs = computed(() => props.jobs.slice(0, 8))
const scriptRuns = computed(() => scripts.data.value ?? [])
function tone(state: string): string {
  if (state === 'completed' || state === 'Completed') return 'ok'
  if (['failed', 'interrupted', 'Failed', 'Unreadable'].includes(state)) return 'bad'
  if (LIVE.has(state)) return 'live'
  return 'quiet'
}
/** the server's own trace counts as a bar (never a guessed percentage) */
const share = (done: number | undefined, total: number | undefined) => (done !== undefined && total ? Math.min(1, done / total) : 0)
</script>

<template>
  <div class="proc" data-testid="processes">
    <StateBlock v-if="!jobs.length && !scriptRuns.length" kind="empty" :title="t('projects.processes.none')" plain />
    <ul v-if="jobs.length" class="proc__list">
      <li v-for="j in jobs" :key="j.job_id" class="proc__row" :data-job="j.job_id" :data-state="j.state">
        <div class="proc__line">
          <span class="proc__state" :class="`proc__state--${tone(j.state)}`">
            <LoaderCircle v-if="LIVE.has(j.state)" :size="14" class="at-spin" aria-hidden="true" />{{ t(`job.${j.state}`) }}
          </span>
          <bdi dir="auto" class="proc__name">{{ (j.experiment as { name?: string }).name ?? '—' }}</bdi>
          <bdi dir="ltr" class="proc__ids">{{ j.carriers.join(' ') }}</bdi>
          <span class="proc__fill" />
          <button
            v-if="ACTIVE.has(j.state)"
            type="button"
            class="at-btn at-btn--danger at-btn--sm"
            :disabled="j.state === 'cancelling'"
            :title="t('job.cancelHint')"
            data-testid="process-cancel"
            @click="cancelJob.mutate({ jobId: j.job_id })"
          >
            {{ t('job.cancelRunning') }}
          </button>
        </div>
        <div class="proc__facts">
          <span class="proc__progress">
            <span class="proc__bar" aria-hidden="true"><span :style="{ inlineSize: `${share(j.done, j.total) * 100}%` }" /></span>
            <bdi dir="ltr" class="num">{{ t('job.traces', { done: j.done, total: j.total }) }}</bdi>
          </span>
          <span v-if="j.retries" class="num">{{ t('job.retries', { n: j.retries }) }}</span>
          <span>{{ t('projects.processes.started', { date: stamp(j.started_at ?? j.created_at) }) }}</span>
          <span v-if="j.state === 'queued' && j.not_before" class="proc__warn" data-testid="process-scheduled">{{ t('projects.processes.scheduled', { date: stamp(j.not_before) }) }}</span>
          <span v-if="j.output_run" class="proc__out">{{ t('job.output') }} <bdi dir="ltr">{{ j.output_run }}</bdi></span>
        </div>
        <p v-if="j.error" class="proc__error" dir="ltr" lang="en">{{ j.error }}</p>
        <details class="proc__log">
          <summary><ChevronRight :size="14" class="proc__chev" aria-hidden="true" />{{ t('job.log') }}</summary>
          <pre class="code proc__pre" dir="ltr" data-testid="process-log">{{ j.log_tail.join('\n') || '—' }}</pre>
        </details>
      </li>
    </ul>

    <template v-if="scriptRuns.length">
      <h4 class="proc__head">{{ t('projects.processes.scripts') }}</h4>
      <ul class="proc__list">
        <li v-for="r in scriptRuns" :key="r.id" class="proc__row" :data-script-run="r.id">
          <div class="proc__line">
            <span class="proc__state" :class="`proc__state--${tone(r.execution)}`">{{ t(`projects.processes.execution.${r.execution.toLowerCase()}`) }}</span>
            <bdi dir="ltr" class="proc__name">{{ r.title }}</bdi>
            <span class="proc__fill" />
            <button v-if="r.running" type="button" class="at-btn at-btn--danger at-btn--sm" @click="cancelScript.mutate({ runId: r.id })">{{ t('job.cancelRunning') }}</button>
          </div>
          <div class="proc__facts">
            <span v-if="r.progress" class="proc__progress">
              <span class="proc__bar" aria-hidden="true"><span :style="{ inlineSize: `${share(r.progress[0], r.progress[1]) * 100}%` }" /></span>
              <bdi dir="ltr" class="num">{{ t('job.traces', { done: r.progress[0], total: r.progress[1] }) }}</bdi>
            </span>
            <span>{{ t('projects.processes.started', { date: stamp(r.started_utc) }) }}</span>
            <span v-if="r.output_run" class="proc__out">{{ t('job.output') }} <bdi dir="ltr">{{ r.output_run }}</bdi></span>
          </div>
          <p v-if="r.error" class="proc__error" dir="ltr" lang="en">{{ r.error }}</p>
          <details class="proc__log">
            <summary><ChevronRight :size="14" class="proc__chev" aria-hidden="true" />{{ t('job.log') }}</summary>
            <pre class="code proc__pre" dir="ltr">{{ r.log_tail.join('\n') || '—' }}</pre>
          </details>
        </li>
      </ul>
    </template>
  </div>
</template>

<style scoped>
.proc {
  display: grid;
  gap: 8px;
}
.proc__list {
  margin: 0;
  padding: 0;
  list-style: none;
}
.proc__row {
  display: grid;
  gap: 6px;
  padding: 12px 0;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.proc__row:first-child {
  padding-block-start: 4px;
}
.proc__line {
  display: flex;
  align-items: center;
  gap: 10px;
  min-inline-size: 0;
}
.proc__state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: none;
  font-weight: 600;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.proc__state--ok {
  color: rgb(var(--v-theme-success));
}
.proc__state--bad {
  color: rgb(var(--v-theme-error));
}
.proc__state--live {
  color: rgb(var(--v-theme-info));
}
.proc__name {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.proc__ids {
  flex: none;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.proc__fill {
  flex: 1;
}
.proc__facts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 16px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.proc__progress {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.proc__bar {
  inline-size: 96px;
  block-size: 4px;
  border-radius: 2px;
  overflow: hidden;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.proc__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-info));
}
.proc__warn {
  color: rgb(var(--v-theme-warning));
}
.proc__out {
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.proc__error {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-error));
  text-align: start;
  overflow-wrap: anywhere;
}
.proc__log summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  cursor: pointer;
  list-style: none;
}
.proc__log summary::-webkit-details-marker {
  display: none;
}
.proc__log summary:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.proc__chev {
  transition: rotate 120ms ease-out;
}
[dir='rtl'] .proc__chev {
  rotate: 180deg;
}
.proc__log[open] .proc__chev {
  rotate: 90deg;
}
.proc__pre {
  max-block-size: 12rem;
  overflow: auto;
  margin-block-start: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 0.75rem;
  line-height: 1.5;
  white-space: pre;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
}
.proc__head {
  margin-block-start: 12px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
@media (prefers-reduced-motion: reduce) {
  .proc__chev {
    transition: none;
  }
}
</style>
