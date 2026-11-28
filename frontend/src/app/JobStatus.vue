<script setup lang="ts">
import { CircleCheck, CircleSlash, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListJobs } from '@/api/generated/jobs/jobs'

const { t } = useI18n()

// Real job state from the run's own log (GET /api/v1/jobs). Phase 2 replaces polling by server events.
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: (q) => (q.state.data?.some((j) => j.execution === 'Running') ? 1500 : 6000) } })
const running = computed(() => jobs.data.value?.find((j) => j.execution === 'Running'))
const last = computed(() => jobs.data.value?.[0])
const progress = computed(() => (running.value && running.value.total ? running.value.done / running.value.total : 0))
</script>

<template>
  <v-menu location="bottom end" :close-on-content-click="false">
    <template #activator="{ props }">
      <button v-bind="props" type="button" class="job tw:flex tw:h-7 tw:min-w-0 tw:items-center tw:gap-2 tw:rounded-control tw:px-2 tw:text-xs" :class="{ 'job--running': running }" :aria-label="running ? `${t('job.running')}: ${t('job.traces', { done: running.done, total: running.total })}` : t('job.idle')" aria-live="polite">
        <template v-if="running">
          <LoaderCircle :size="14" class="job__spin" />
          <span class="tw:truncate">{{ running.evaluating ? t('job.evaluating') : t('job.traces', { done: running.done, total: running.total }) }}</span>
          <span class="job__bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(progress * 100)}%` }" /></span>
        </template>
        <template v-else-if="last">
          <CircleCheck v-if="last.execution === 'Completed'" :size="14" class="tw:text-ok" />
          <TriangleAlert v-else-if="last.execution === 'Failed'" :size="14" class="tw:text-bad" />
          <CircleSlash v-else :size="14" class="tw:text-ink-3" />
          <span class="tw:hidden tw:truncate tw:text-ink-2 tw:2xl:inline">{{ t('job.idle') }}</span>
        </template>
        <span v-else class="tw:text-ink-3">{{ t('job.idle') }}</span>
      </button>
    </template>
    <v-card min-width="320" max-width="420" class="tw:border tw:border-line">
      <div class="tw:px-3 tw:pt-2 tw:pb-1 tw:text-xs tw:font-semibold tw:text-ink-2">{{ running ? t('job.running') : t('job.idle') }}</div>
      <ul class="tw:max-h-80 tw:overflow-auto tw:px-1 tw:pb-2">
        <li v-for="j in jobs.data.value ?? []" :key="j.job_id" class="tw:rounded-control tw:px-2 tw:py-1.5 tw:hover:bg-surface-variant">
          <div class="tw:flex tw:items-center tw:justify-between tw:gap-2 tw:text-xs">
            <span class="tw:truncate tw:font-medium">{{ (j.experiment as Record<string, string>)?.name ?? j.job_id }}</span>
            <span :class="{ 'tw:text-ok': j.execution === 'Completed', 'tw:text-bad': j.execution === 'Failed', 'tw:text-accent': j.execution === 'Running' }">
              {{ t(`job.${j.execution.toLowerCase()}`) }}
            </span>
          </div>
          <div class="tw:flex tw:gap-3 tw:text-2xs tw:text-ink-3">
            <bdi dir="ltr" class="num mono">{{ j.job_id }}</bdi>
            <span class="num">{{ t('job.traces', { done: j.done, total: j.total }) }}</span>
            <span v-if="j.retries" class="num">{{ t('job.retries', { n: j.retries }) }}</span>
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
