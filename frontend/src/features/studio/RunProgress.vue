<script setup lang="ts">
/**
 * A running simulation of this experiment, as the legacy workspace showed it: the band, station, sector and bearing
 * being traced; cached / new / committed / left traces; elapsed and remaining time (the run's own estimate,
 * RunState.remaining_seconds) and worker retries; Cancel. Every number is the job's (GET /api/v1/jobs, refreshed by the
 * server's events); the job API cancels. The bar is the job's own done / total, never a fake counter.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { getListJobsQueryKey, useCancelJob } from '@/api/generated/jobs/jobs'
import type { Job } from '@/api/generated/model'
import { progressView } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { ltr } from '@/features/studio/text'
import { ghz } from '@/lib/format'

const props = defineProps<{ job: Job }>()
const { t } = useI18n()
const d = useStudioData()
const client = useQueryClient()
const cancel = useCancelJob({ mutation: { onSettled: () => client.invalidateQueries({ queryKey: getListJobsQueryKey() }) } })

const v = computed(() => progressView(props.job))
const carrierName = (id: string) => {
  const c = d.carriers.value.find((x) => x.id === id)
  return ltr(c ? `${ghz(c.frequency_hz)} GHz` : id)
}
const fraction = computed(() => (v.value.total ? Math.min(v.value.done / v.value.total, 1) : 0))
const state = computed(() => (props.job.state === 'queued' ? t('job.queued') : props.job.state === 'cancelling' ? t('job.cancelling') : v.value.evaluating ? t('job.evaluating') : t('job.running')))
</script>

<template>
  <section class="rp" role="status" aria-live="polite" :aria-label="t('studio.run.title')" data-testid="run-progress" :data-state="job.state">
    <div class="rp__head">
      <span class="rp__spin at-spin" aria-hidden="true" />
      <strong class="rp__state">{{ state }}</strong>
      <span class="rp__count">{{ t('job.traces', { done: v.done, total: v.total }) }}</span>
      <span class="rp__grow" />
      <button type="button" class="at-btn at-btn--sm at-btn--danger" :disabled="job.state === 'cancelling' || cancel.isPending.value" :title="t('job.cancelHint')" data-testid="run-cancel" @click="cancel.mutate({ jobId: job.job_id })">
        {{ t('job.cancelRunning') }}
      </button>
    </div>
    <div
      class="rp__bar"
      role="progressbar"
      :aria-valuenow="v.done"
      :aria-valuemin="0"
      :aria-valuemax="v.total"
      :aria-label="t('job.traces', { done: v.done, total: v.total })"
    >
      <span :style="{ inlineSize: `${Math.round(fraction * 100)}%` }" />
    </div>
    <p v-if="v.current" class="rp__line" data-testid="run-current">
      {{ t('studio.progress.current', { carrier: carrierName(v.current.carrier), station: ltr(v.current.station), sector: ltr(v.current.sector) }) }}
      <bdi v-if="v.current.bearing !== null" dir="ltr" class="num">({{ Number(v.current.bearing.toFixed(1)) }}°)</bdi>
    </p>
    <p class="rp__line num" data-testid="run-counts">{{ t('studio.progress.counts', { cached: v.cached, toTrace: v.toTrace, committed: v.committed, left: v.left }) }}</p>
    <p v-if="v.elapsed !== null || v.remaining || v.retries" class="rp__line rp__muted">
      <span v-if="v.elapsed !== null">{{ t('studio.progress.elapsed', { s: ltr(v.elapsed.toFixed(0)) }) }}</span>
      <span v-if="v.remaining"> · {{ t('studio.progress.remaining', { m: ltr((v.remaining / 60).toFixed(1)) }) }}</span>
      <span v-if="v.retries"> · {{ t('job.retries', { n: v.retries }) }}</span>
    </p>
  </section>
</template>

<style scoped>
.rp {
  display: grid;
  gap: 6px;
  inline-size: 360px;
  max-inline-size: 100%;
  padding: 10px 12px;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1), inset 0 0 0 1.5px rgba(var(--v-theme-info), 0.55);
  pointer-events: auto;
}
.rp__head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
}
.rp__spin {
  flex: none;
  inline-size: 14px;
  block-size: 14px;
  border: 2px solid rgb(var(--v-theme-info));
  border-inline-end-color: transparent;
  border-radius: 50%;
}
.rp__state {
  font-weight: 600;
  color: rgb(var(--v-theme-info));
}
.rp__count {
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.rp__grow {
  flex: 1;
}
.rp__bar {
  block-size: 4px;
  overflow: hidden;
  border-radius: 2px;
  background: rgb(var(--v-theme-border));
}
.rp__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-info));
  transition: inline-size 300ms ease-out;
}
.rp__line {
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-2));
}
.rp__muted {
  color: rgb(var(--v-theme-ink-3));
}
@media (prefers-reduced-motion: reduce) {
  .rp__bar > span {
    transition: none;
  }
}
</style>
