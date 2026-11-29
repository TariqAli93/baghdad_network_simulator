<script setup lang="ts">
/**
 * The state of the shown result (the legacy workspace's states): current (evaluated from the cache, or a saved
 * run's recorded arrays of exactly this design), stale (edits since; the last result dimmed), not simulated (N traces
 * missing, with the run's own time estimate), running (job progress from the event stream), or why there is none.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Job } from '@/api/generated/model'
import { useDesign, type ResultKind } from '@/features/studio/design'

const props = defineProps<{ kind: ResultKind; job: Job | null }>()
const { t } = useI18n()
const design = useDesign()

const missing = computed(() => Number(design.shownTraces.value?.missing ?? design.refusal.value?.details.missing ?? 0))
const estimate = computed(() => design.shownTraces.value?.estimate_seconds ?? null)
const text = computed(() => {
  const e = design.current.value
  switch (props.kind) {
    case 'current':
      return e?.source === 'run' ? t('studio.result.fromRun', { run: e.run_id ?? '' }) : t('studio.result.cache')
    case 'stale':
      return t('studio.result.stale', { n: missing.value })
    case 'not_simulated':
      return t('studio.result.notSimulated', { n: missing.value }) + (estimate.value ? ` · ${t('studio.result.estimate', { m: (estimate.value / 60).toFixed(1) })}` : '')
    case 'running': {
      const j = props.job
      return j ? `${t('studio.result.running')} · ${t('studio.run.progress', { done: j.done, total: j.total })}` : t('studio.result.running')
    }
    case 'empty':
      return t('studio.result.empty')
    case 'no_carrier':
      return t('studio.result.noCarrier')
    case 'no_transmitter':
      return t('studio.result.noTransmitter')
    case 'invalid':
      return t('studio.result.invalid')
    default:
      return t('studio.result.checking')
  }
})
</script>

<template>
  <div class="state tw:flex tw:items-baseline tw:gap-2 tw:rounded-panel tw:border tw:px-2 tw:py-1 tw:text-2xs" :class="`state--${kind}`" role="status" data-testid="result-state" :data-kind="kind">
    <span v-if="kind === 'current'" class="tw:font-semibold">{{ t('studio.result.current') }}</span>
    <span>{{ text }}</span>
  </div>
</template>

<style scoped>
.state {
  background: rgba(var(--v-theme-surface), 0.95);
  border-color: rgb(var(--v-theme-border));
  border-inline-start-width: 3px;
}
.state--current {
  border-inline-start-color: rgb(var(--v-theme-success));
}
.state--stale,
.state--not_simulated {
  border-inline-start-color: rgb(var(--v-theme-stale));
  color: rgb(var(--v-theme-stale));
}
.state--running {
  border-inline-start-color: rgb(var(--v-theme-info));
}
.state--invalid {
  border-inline-start-color: rgb(var(--v-theme-error));
  color: rgb(var(--v-theme-error));
}
</style>
