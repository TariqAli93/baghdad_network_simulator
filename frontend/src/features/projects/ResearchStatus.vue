<script setup lang="ts">
/**
 * Research status (legacy Research status page): the study district's dataset, the configuration and the validation
 * state, the readiness indicators and the general limitations, all from the core (GET /api/v1/projects/research-status:
 * bns.app.research_status, bns.analysis.readiness) with the legacy wording (bns.i18n) in the interface language.
 * Information only: none of it blocks a simulation; a run's standing is its own classification.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetResearchStatus } from '@/api/generated/projects/projects'
import QueryState from '@/features/projects/QueryState.vue'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const status = useGetResearchStatus(computed(() => ({ lang: ui.lang })), { query: { staleTime: 60_000 } })
const s = computed(() => status.data.value ?? null)
function stateClass(state: string): string {
  if (state === 'Completed' || state === 'Ready' || state === 'Research Baseline' || state === 'Synthetic Data Complete') return 'tw:text-ok'
  if (state === 'Incomplete data') return 'tw:text-bad'
  return 'tw:text-warn'
}
</script>

<template>
  <div class="tw:px-4" data-testid="research-status">
    <QueryState :loading="status.isLoading.value" :error="status.error.value" compact @retry="status.refetch()" />
    <template v-if="s">
      <p class="tw:mb-2 tw:text-2xs tw:text-ink-3">{{ s.note }}</p>
      <p class="tw:mb-3 tw:text-xs">
        {{ t('projects.status.area') }} <bdi dir="auto" class="tw:font-medium">{{ s.area.label }}</bdi>
        <span v-if="s.area.receiver_area_m"> · <bdi dir="ltr" class="num">{{ s.area.receiver_area_m.map((v) => v / 1000).join(' × ') }} km</bdi></span>
        · {{ t('projects.status.primary') }} <bdi dir="ltr" class="mono tw:text-2xs">{{ s.area.variant }}</bdi>
      </p>
      <dl class="tw:mb-3 tw:grid tw:gap-2 tw:text-xs tw:md:grid-cols-2">
        <div class="tw:rounded-panel tw:border tw:border-line tw:p-2" data-testid="status-dataset" :data-state="s.dataset.state">
          <dt class="tw:font-semibold tw:text-ink-2">{{ t('projects.status.dataset') }}</dt>
          <dd class="tw:mt-1">{{ s.dataset.text }}</dd>
        </div>
        <div class="tw:rounded-panel tw:border tw:border-line tw:p-2" data-testid="status-configuration" :data-state="s.configuration.state">
          <dt class="tw:font-semibold tw:text-ink-2">{{ t('projects.status.configuration') }}</dt>
          <dd class="tw:mt-1">{{ s.configuration.text }}</dd>
        </div>
        <div class="tw:rounded-panel tw:border tw:border-line tw:p-2" data-testid="status-validation" :data-done="s.validation.done">
          <dt class="tw:font-semibold tw:text-ink-2">{{ t('projects.status.validation') }}</dt>
          <dd class="tw:mt-1">{{ s.validation.text }}</dd>
        </div>
        <div class="tw:rounded-panel tw:border tw:border-line tw:p-2">
          <dt class="tw:font-semibold tw:text-ink-2">{{ t('projects.status.classification') }}</dt>
          <dd class="tw:mt-1">{{ s.classification_text }}</dd>
        </div>
      </dl>
      <h4 class="tw:mb-1 tw:text-2xs tw:font-semibold tw:text-ink-2">{{ t('projects.status.indicators') }}</h4>
      <div class="tw:overflow-x-auto">
        <table class="tbl tw:w-full tw:text-xs" data-testid="readiness-table">
          <thead class="tw:bg-surface-variant tw:text-ink-2">
            <tr>
              <th class="tw:ps-3 tw:pe-2 tw:py-1.5 tw:text-start tw:font-medium">{{ t('projects.status.item') }}</th>
              <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.status.state') }}</th>
              <th class="tw:pe-3 tw:ps-2 tw:text-start tw:font-medium">{{ t('projects.status.details') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="i in s.indicators" :key="i.id" :data-indicator="i.id" :data-state="i.state">
              <td class="tw:ps-3 tw:pe-2 tw:py-1.5">{{ i.title }}</td>
              <td class="tw:px-2 tw:font-medium" :class="stateClass(i.state)">{{ i.state_text }}</td>
              <td class="detail tw:pe-3 tw:ps-2 tw:text-2xs tw:text-ink-2" dir="ltr" lang="en">{{ i.detail }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <h4 class="tw:mt-3 tw:mb-1 tw:text-2xs tw:font-semibold tw:text-ink-2">{{ t('projects.status.limitations') }}</h4>
      <ul class="tw:list-disc tw:ps-5 tw:text-xs tw:text-ink-2" data-testid="status-limitations">
        <li v-for="l in s.limitations" :key="l.key" class="tw:mb-1">{{ l.text }}</li>
      </ul>
    </template>
  </div>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  vertical-align: top;
}
.detail {
  text-align: start;
  min-inline-size: 16rem;
}
</style>
