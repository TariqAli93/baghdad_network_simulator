<script setup lang="ts">
/**
 * The facts a result must be read with: the run's recorded classification (never decided here) with its recorded
 * label, its dataset, profile, stations, backend and time, and — set apart, because they change how every number below
 * reads — why it was invalidated, how it deviates from the research baseline, and whether its dataset is fit for
 * research.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RunDetail } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import { stamp } from '@/lib/format'

const props = defineProps<{ run: RunDetail }>()
const { t } = useI18n()

const profile = computed(() => props.run.profile as Record<string, unknown>)
const rays = computed(() => (typeof profile.value.rays_per_site === 'number' ? profile.value.rays_per_site.toExponential(0).replace('+', '') : null))
const backend = computed(() => {
  const be = (props.run.backend ?? {}) as Record<string, unknown>
  return String(be.name ?? '—').toUpperCase()
})
const stations = computed(() => props.run.stations.filter((s) => s.in_run).length)
</script>

<template>
  <div class="rc" data-testid="run-context">
    <div class="rc__class">
      <ClassificationBadge :result="run.classification.result" :label="run.classification.label" />
      <bdi dir="ltr" lang="en" class="rc__label" :title="run.classification.details">{{ run.classification.label }}</bdi>
    </div>
    <dl class="rc__facts">
      <div class="rc__fact rc__fact--wide">
        <dt>{{ t('analysis.context.dataset') }}</dt>
        <dd><bdi dir="ltr" class="rc__mono" :title="`${run.area.name} / ${run.area.variant ?? '—'}`">{{ run.area.name }} / {{ run.area.variant ?? '—' }}</bdi></dd>
      </div>
      <div class="rc__fact">
        <dt>{{ t('analysis.context.profile') }}</dt>
        <dd><bdi dir="ltr" class="num">{{ profile.name ?? '—' }} · {{ profile.cell_size_m ?? '—' }} m<template v-if="rays"> · {{ rays }}</template></bdi></dd>
      </div>
      <div class="rc__fact">
        <dt>{{ t('analysis.context.stations') }}</dt>
        <dd class="num">{{ stations }}</dd>
      </div>
      <div class="rc__fact">
        <dt>{{ t('analysis.context.backend') }}</dt>
        <dd><bdi dir="ltr">{{ backend }}</bdi></dd>
      </div>
      <div class="rc__fact">
        <dt>{{ t('analysis.context.created') }}</dt>
        <dd><bdi dir="ltr" class="num">{{ stamp(run.created_utc) }} UTC</bdi></dd>
      </div>
    </dl>
    <p v-if="run.invalid_reason" class="at-callout at-callout--bad" role="alert">
      {{ t('analysis.context.invalid') }} <bdi dir="ltr" lang="en">{{ run.invalid_reason }}</bdi>
    </p>
    <div v-if="run.classification.deviations.length" class="at-callout at-callout--custom rc__dev">
      <p class="rc__dev-title">{{ t('analysis.context.deviations') }}</p>
      <ul class="rc__list">
        <li v-for="(dv, i) in run.classification.deviations" :key="i"><bdi dir="ltr" lang="en">{{ dv }}</bdi></li>
      </ul>
    </div>
    <p v-if="run.area.fit_for_research === false" class="at-callout at-callout--warn">{{ t('analysis.context.notFit') }}</p>
  </div>
</template>

<style scoped>
.rc {
  display: grid;
  gap: 10px;
  padding-block-end: 20px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.rc__class {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.rc__label {
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.8125rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-2));
}
.rc__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 28px;
}
.rc__fact {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.rc__fact--wide {
  max-inline-size: 100%;
}
.rc__fact dt {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.rc__fact dd {
  overflow: hidden;
  font-size: 0.8125rem;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink));
}
.rc__dev-title {
  font-weight: 600;
}
.rc__list {
  display: grid;
  gap: 2px;
  margin-block-start: 4px;
  padding-inline-start: 18px;
  list-style: disc;
  font-size: 0.75rem;
}
</style>
