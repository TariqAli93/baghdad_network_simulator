<script setup lang="ts">
/** One scene build: state, variant, times, the database import that follows, and the last lines of its log. */
import { CircleCheck, CircleX, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { stamp } from '@/features/projects/util'
import { isActive, type Build } from '@/features/study-area/api'

const props = defineProps<{ build: Build }>()
const { t } = useI18n()

const icon = computed(() => (isActive(props.build.state) ? LoaderCircle : props.build.state === 'completed' ? CircleCheck : props.build.state === 'failed' ? CircleX : TriangleAlert))
const tone = computed(() => (props.build.state === 'completed' ? 'tw:text-ok' : props.build.state === 'failed' ? 'tw:text-bad' : isActive(props.build.state) ? 'tw:text-ink-2' : 'tw:text-warn'))
</script>

<template>
  <div class="card tw:rounded-control tw:px-2 tw:py-1.5" data-testid="build-card" :data-state="build.state">
    <div class="tw:flex tw:items-center tw:gap-1.5 tw:text-2xs" :class="tone" role="status" aria-live="polite">
      <component :is="icon" :size="13" :class="{ spin: isActive(build.state) }" aria-hidden="true" />
      <span class="tw:font-medium">{{ t(`studyArea.build.states.${build.state}`) }}</span>
      <bdi dir="ltr" class="mono tw:ms-auto tw:truncate tw:text-ink-3">{{ build.variant }}</bdi>
    </div>
    <p class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">
      {{ t('studyArea.build.started', { when: stamp(build.started_utc ?? build.created_utc) }) }}
      <template v-if="build.seconds != null"> · {{ t('studyArea.build.seconds', { s: build.seconds.toFixed(1) }) }}</template>
      <template v-if="build.exit_code != null"> · {{ t('studyArea.build.exit', { code: build.exit_code }) }}</template>
      <template v-if="build.database_import"> · {{ t(`studyArea.build.import.${build.database_import.state}`, build.database_import.state) }}<template v-if="build.database_import.resumed"> ({{ t('studyArea.build.import.resumed') }})</template></template>
    </p>
    <p v-if="build.options.observations" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">
      {{ t('studyArea.build.withObservations', { n: build.options.observation_count }) }}
      <bdi dir="ltr" class="mono">{{ build.options.observations }} · {{ (build.options.observations_sha256 ?? '').slice(0, 12) }}</bdi>
    </p>
    <p v-if="build.note" class="rec tw:mt-1 tw:text-2xs tw:text-ink-3 tw:text-start" dir="ltr" lang="en">{{ build.note }}</p>
    <p v-if="build.error" class="rec tw:mt-1 tw:text-2xs tw:text-bad tw:text-start" dir="ltr" lang="en">{{ build.error }}</p>
    <pre v-if="build.log_tail.length" class="log tw:mt-1" dir="ltr" lang="en" data-testid="build-log">{{ build.log_tail.join('\n') }}</pre>
  </div>
</template>

<style scoped>
.card {
  border: 1px solid rgb(var(--v-theme-border));
}
.rec {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.log {
  max-block-size: 9rem;
  overflow: auto;
  font-size: 0.625rem;
  line-height: 0.9rem;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
  border-radius: 4px;
  padding: 4px 6px;
}
.spin {
  animation: spin 1s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .spin {
    animation: none;
  }
}
</style>
