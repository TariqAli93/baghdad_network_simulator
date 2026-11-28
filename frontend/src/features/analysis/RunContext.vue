<script setup lang="ts">
/**
 * The facts a result must be read with: the run's recorded classification (never decided here), its dataset,
 * profile, stations and backend, deviations from the research baseline and, when present, why it was invalidated.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RunDetail } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import { stamp } from '@/features/analysis/runs'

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
  <div class="tw:grid tw:gap-1.5 tw:border-b tw:border-line tw:bg-surface tw:px-4 tw:py-2.5 tw:text-xs">
    <div class="tw:flex tw:min-w-0 tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1">
      <ClassificationBadge :result="run.classification.result" :label="run.classification.label" />
      <bdi dir="ltr" lang="en" class="tw:min-w-0 tw:truncate tw:text-ink-2" :title="run.classification.details">{{ run.classification.label }}</bdi>
    </div>
    <dl class="an-facts tw:flex tw:flex-wrap tw:gap-x-4 tw:gap-y-1 tw:text-ink-2">
      <div class="tw:flex tw:min-w-0 tw:gap-1.5">
        <dt class="tw:text-ink-3">{{ t('analysis.context.dataset') }}</dt>
        <dd class="tw:min-w-0 tw:truncate"><bdi dir="ltr" class="mono">{{ run.area.name }} / {{ run.area.variant ?? '—' }}</bdi></dd>
      </div>
      <div class="tw:flex tw:gap-1.5">
        <dt class="tw:text-ink-3">{{ t('analysis.context.profile') }}</dt>
        <dd><bdi dir="ltr" class="num">{{ profile.name ?? '—' }} · {{ profile.cell_size_m ?? '—' }} m<template v-if="rays"> · {{ rays }}</template></bdi></dd>
      </div>
      <div class="tw:flex tw:gap-1.5">
        <dt class="tw:text-ink-3">{{ t('analysis.context.stations') }}</dt>
        <dd class="num">{{ stations }}</dd>
      </div>
      <div class="tw:flex tw:gap-1.5">
        <dt class="tw:text-ink-3">{{ t('analysis.context.backend') }}</dt>
        <dd><bdi dir="ltr">{{ backend }}</bdi></dd>
      </div>
      <div class="tw:flex tw:gap-1.5">
        <dt class="tw:text-ink-3">{{ t('analysis.context.created') }}</dt>
        <dd><bdi dir="ltr" class="num">{{ stamp(run.created_utc) }} UTC</bdi></dd>
      </div>
    </dl>
    <p v-if="run.invalid_reason" class="tw:text-bad" role="alert">
      {{ t('analysis.context.invalid') }} <bdi dir="ltr" lang="en">{{ run.invalid_reason }}</bdi>
    </p>
    <p v-if="run.classification.deviations.length" class="tw:flex tw:min-w-0 tw:gap-1.5 tw:text-warn">
      <span class="tw:shrink-0">{{ t('analysis.context.deviations') }}</span>
      <bdi dir="ltr" lang="en" class="tw:min-w-0 tw:truncate" :title="run.classification.deviations.join('; ')">{{ run.classification.deviations.join('; ') }}</bdi>
    </p>
    <p v-if="run.area.fit_for_research === false" class="tw:text-2xs tw:text-ink-3">{{ t('analysis.context.notFit') }}</p>
  </div>
</template>
