<script setup lang="ts">
/**
 * A running simulation of this experiment, as the legacy workspace showed it: the band, station, sector and bearing
 * being traced; cached / new / committed / left traces; elapsed and remaining time (the run's own estimate,
 * RunState.remaining_seconds) and worker retries; Cancel. Every number is the job's (GET /api/v1/jobs, refreshed by the
 * server's events); the job API cancels.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getListJobsQueryKey, useCancelJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { progressView } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'

const props = defineProps<{ job: Job }>()
const { t } = useI18n()
const d = useStudioData()
const client = useQueryClient()
const cancel = useCancelJob({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListJobsQueryKey() }) } })

const v = computed(() => progressView(props.job))
const carrierName = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return c ? `${(c.frequency_hz / 1e9).toFixed(c.frequency_hz % 1e8 === 0 ? 1 : 2)} GHz` : id
}
const fraction = computed(() => (v.value.total ? Math.min(v.value.done / v.value.total, 1) : 0))
</script>

<template>
  <div class="tw:grid tw:gap-1 tw:rounded-panel tw:border tw:border-line tw:bg-surface/95 tw:p-2 tw:text-2xs" role="status" aria-live="polite" data-testid="run-progress" :data-state="job.state">
    <div class="tw:flex tw:items-center tw:gap-2">
      <span class="tw:font-semibold">{{ job.state === 'queued' ? t('job.queued') : job.state === 'cancelling' ? t('job.cancelling') : v.evaluating ? t('job.evaluating') : t('job.running') }}</span>
      <span class="num">{{ t('job.traces', { done: v.done, total: v.total }) }}</span>
      <div class="tw:flex-1" />
      <v-btn size="x-small" variant="outlined" color="error" :disabled="job.state === 'cancelling'" :loading="cancel.isPending.value" :title="t('job.cancelHint')" data-testid="run-cancel" @click="cancel.mutate({ jobId: job.job_id })">
        {{ t('job.cancelRunning') }}
      </v-btn>
    </div>
    <div class="bar" aria-hidden="true"><span :style="{ inlineSize: `${Math.round(fraction * 100)}%` }" /></div>
    <p v-if="v.current" data-testid="run-current">
      {{ t('studio.progress.current', { carrier: carrierName(v.current.carrier), station: v.current.station, sector: v.current.sector }) }}
      <bdi v-if="v.current.bearing !== null" dir="ltr" class="num">({{ Number(v.current.bearing.toFixed(1)) }}°)</bdi>
    </p>
    <p class="num" data-testid="run-counts">{{ t('studio.progress.counts', { cached: v.cached, toTrace: v.toTrace, committed: v.committed, left: v.left }) }}</p>
    <p class="num">
      <span v-if="v.elapsed !== null">{{ t('studio.progress.elapsed', { s: v.elapsed.toFixed(0) }) }}</span>
      <span v-if="v.remaining"> · {{ t('studio.progress.remaining', { m: (v.remaining / 60).toFixed(1) }) }}</span>
      <span v-if="v.retries"> · {{ t('job.retries', { n: v.retries }) }}</span>
    </p>
  </div>
</template>

<style scoped>
.bar {
  block-size: 3px;
  background: rgb(var(--v-theme-border));
  border-radius: 2px;
  overflow: hidden;
}
.bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-info));
}
</style>
