<script setup lang="ts">
/** One scene build: its state as the server reports it, the variant, times, the database import that follows, the log tail. */
import { CircleCheck, CircleX, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { isActive, type Build } from '@/features/study-area/api'
import { stamp } from '@/lib/format'

const props = defineProps<{ build: Build }>()
const { t } = useI18n()

const icon = computed(() => (isActive(props.build.state) ? LoaderCircle : props.build.state === 'completed' ? CircleCheck : props.build.state === 'failed' ? CircleX : TriangleAlert))
const tone = computed(() => (props.build.state === 'completed' ? 'ok' : props.build.state === 'failed' ? 'bad' : isActive(props.build.state) ? 'live' : 'warn'))
</script>

<template>
  <div class="bc" :class="`bc--${tone}`" data-testid="build-card" :data-state="build.state">
    <div class="bc__head" role="status" aria-live="polite">
      <component :is="icon" :size="15" :class="{ 'at-spin': isActive(build.state) }" aria-hidden="true" />
      <span class="bc__state">{{ t(`studyArea.build.states.${build.state}`) }}</span>
      <bdi dir="ltr" class="bc__variant">{{ build.variant }}</bdi>
    </div>
    <p class="bc__facts">
      <span>{{ t('studyArea.build.started', { when: stamp(build.started_utc ?? build.created_utc) }) }}</span>
      <span v-if="build.seconds != null"><bdi dir="ltr" class="num">{{ t('studyArea.build.seconds', { s: build.seconds.toFixed(1) }) }}</bdi></span>
      <span v-if="build.exit_code != null">{{ t('studyArea.build.exit', { code: build.exit_code }) }}</span>
      <span v-if="build.database_import">
        {{ t(`studyArea.build.import.${build.database_import.state}`, build.database_import.state) }}<template v-if="build.database_import.resumed"> ({{ t('studyArea.build.import.resumed') }})</template>
      </span>
    </p>
    <p v-if="build.fingerprint" class="bc__facts"><bdi dir="ltr">SHA-256: {{ build.fingerprint }}</bdi></p>
    <p v-if="build.options.observations" class="bc__facts">
      {{ t('studyArea.build.withObservations', { n: build.options.observation_count }) }}
      <bdi dir="ltr">{{ build.options.observations }} · {{ (build.options.observations_sha256 ?? '').slice(0, 12) }}</bdi>
    </p>
    <p v-if="build.note" class="bc__rec" dir="ltr" lang="en">{{ build.note }}</p>
    <p v-if="build.error" class="bc__rec bc__rec--bad" dir="ltr" lang="en">{{ build.error }}</p>
    <pre v-if="build.log_tail.length" class="code bc__log" dir="ltr" lang="en" data-testid="build-log">{{ build.log_tail.join('\n') }}</pre>
  </div>
</template>

<style scoped>
.bc {
  display: grid;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.bc__head {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
}
.bc--ok .bc__head {
  color: rgb(var(--v-theme-success));
}
.bc--bad .bc__head {
  color: rgb(var(--v-theme-error));
}
.bc--live .bc__head {
  color: rgb(var(--v-theme-info));
}
.bc--warn .bc__head {
  color: rgb(var(--v-theme-warning));
}
.bc__state {
  font-size: 0.8125rem;
  font-weight: 600;
}
.bc__variant {
  min-inline-size: 0;
  margin-inline-start: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.bc__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.bc__rec {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.bc__rec--bad {
  color: rgb(var(--v-theme-error));
}
.bc__log {
  max-block-size: 9rem;
  overflow: auto;
  margin: 0;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 0.6875rem;
  line-height: 1.45;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
}
</style>
