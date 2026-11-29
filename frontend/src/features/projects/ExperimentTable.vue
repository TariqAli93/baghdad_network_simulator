<script setup lang="ts">
/**
 * A project's saved experiments, with the state of their simulations (GET /api/v1/jobs) and the legacy History's
 * actions: open in the Studio, run again, rename, duplicate, delete (to .deleted/). The actions are the parent's.
 */
import { EllipsisVertical, ExternalLink, LoaderCircle, Play } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ExperimentSummary, Job } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import CarrierChips from '@/features/projects/CarrierChips.vue'
import { experimentState } from '@/features/projects/history'
import { runAgainReason } from '@/features/projects/reasons'
import SortButton from '@/features/projects/SortButton.vue'
import { carrierColor, sortRows, type SortDir } from '@/features/projects/util'
import { stamp } from '@/lib/format'

const props = defineProps<{ experiments: ExperimentSummary[]; colors: Record<string, string> | undefined; jobs: Job[]; busy?: string | null }>()
const emit = defineEmits<{ open: [id: string]; runAgain: [e: ExperimentSummary]; rename: [e: ExperimentSummary]; duplicate: [e: ExperimentSummary]; remove: [e: ExperimentSummary] }>()
const { t } = useI18n()

const sortKey = ref<'modified' | 'name'>('modified')
const sortDir = ref<SortDir>('desc')
function toggle(key: 'modified' | 'name'): void {
  if (sortKey.value === key) sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  else {
    sortKey.value = key
    sortDir.value = key === 'name' ? 'asc' : 'desc'
  }
}

const FINISHED = new Set(['Completed', 'Failed', 'Cancelled', 'Interrupted'])
/** the newest job of each experiment (the list is newest first) */
const jobByExperiment = computed(() => {
  const out = new Map<string, Job>()
  for (const j of props.jobs) {
    const id = (j.experiment as Record<string, unknown> | null)?.id
    if (typeof id === 'string' && !out.has(id)) out.set(id, j)
  }
  return out
})
const rows = computed(() =>
  sortRows(props.experiments, (e) => (sortKey.value === 'name' ? e.name.toLowerCase() : e.modified_utc), sortDir.value).map((e) => {
    const job = jobByExperiment.value.get(e.experiment_id) ?? null
    const state = experimentState(e, props.jobs)
    return { e, job, running: !!job && !FINISHED.has(job.execution), state, runReason: runAgainReason(e, state, t) }
  }),
)
function chips(e: ExperimentSummary) {
  return e.carriers.filter((c) => c.selected).map((c) => ({ ...c, color: carrierColor(props.colors, c.id, c.preset) }))
}
function ariaSort(key: string): 'ascending' | 'descending' | 'none' {
  return sortKey.value === key ? (sortDir.value === 'asc' ? 'ascending' : 'descending') : 'none'
}
</script>

<template>
  <div class="tw:overflow-x-auto">
    <table class="tbl tw:w-full tw:text-xs">
      <thead class="tw:bg-surface-variant tw:text-ink-2">
        <tr>
          <th class="tw:ps-3 tw:pe-2 tw:py-1.5 tw:text-start" :aria-sort="ariaSort('name')">
            <SortButton :label="t('projects.experiments.name')" :active="sortKey === 'name'" :dir="sortDir" @toggle="toggle('name')" />
          </th>
          <th class="tw:px-2 tw:text-start" :aria-sort="ariaSort('modified')">
            <SortButton :label="t('projects.experiments.modified')" :active="sortKey === 'modified'" :dir="sortDir" @toggle="toggle('modified')" />
          </th>
          <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('projects.experiments.stations') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.carriersGhz') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.profileBackend') }}</th>
          <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('projects.experiments.runs') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.experiments.state') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.experiments.job') }}</th>
          <th class="tw:pe-3 tw:ps-2"><span class="tw:sr-only">{{ t('projects.actions') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="{ e, job, running, state, runReason } in rows" :key="e.experiment_id" class="tbl__row" :data-experiment="e.experiment_id">
          <td class="tw:ps-3 tw:pe-2 tw:py-1.5">
            <div class="name tw:truncate tw:font-medium tw:text-ink" dir="auto" :title="`${e.name} · ${e.experiment_id}`">{{ e.name }}</div>
            <bdi dir="ltr" class="mono tw:block tw:truncate tw:text-2xs! tw:text-ink-3" :title="e.variant">{{ e.variant }}</bdi>
          </td>
          <td class="tw:px-2"><bdi dir="ltr" class="num">{{ stamp(e.modified_utc) }}</bdi></td>
          <td class="tw:px-2 tw:text-end"><bdi dir="ltr" class="num" :title="t('projects.experiments.stationsHint')">{{ e.enabled_stations }} / {{ e.stations }}</bdi></td>
          <td class="tw:px-2"><CarrierChips :carriers="chips(e)" /></td>
          <td class="tw:px-2"><bdi dir="ltr" class="mono tw:text-2xs!">{{ e.profile }} · {{ e.backend }}</bdi></td>
          <td class="tw:px-2 tw:text-end"><span class="num">{{ e.runs }}</span></td>
          <td class="tw:px-2" :data-state="state">{{ t(`projects.experiments.states.${state}`) }}</td>
          <td class="tw:px-2">
            <span v-if="job && running" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-accent" :title="job.job_id">
              <LoaderCircle :size="13" class="spin" aria-hidden="true" />
              {{ t(`job.${job.execution.toLowerCase()}`) }}
              <span class="num tw:text-2xs">{{ t('job.traces', { done: job.done, total: job.total }) }}</span>
            </span>
            <span v-else-if="job" class="tw:text-2xs" :class="job.execution === 'Failed' ? 'tw:text-bad' : 'tw:text-ink-3'" :title="job.job_id">
              {{ t('projects.experiments.lastJob', { state: t(`job.${job.execution.toLowerCase()}`) }) }}
            </span>
            <span v-else class="tw:text-ink-3">—</span>
          </td>
          <td class="tw:pe-3 tw:ps-2 tw:text-end">
            <v-btn size="x-small" variant="text" color="primary" :prepend-icon="ExternalLink" :aria-label="`${t('projects.openStudio')}: ${e.name}`" data-testid="experiment-open" @click="emit('open', e.experiment_id)">
              {{ t('projects.experiments.open') }}
            </v-btn>
            <ExplainedAction :reason="runReason">
              <v-btn
                size="x-small"
                variant="text"
                :prepend-icon="Play"
                :disabled="!!runReason"
                :loading="busy === `run:${e.experiment_id}`"
                :title="t('projects.experiments.runAgainHint')"
                :aria-label="`${t('projects.experiments.runAgain')}: ${e.name}`"
                data-testid="experiment-run-again"
                @click="emit('runAgain', e)"
              >
                {{ t('projects.experiments.runAgain') }}
              </v-btn>
            </ExplainedAction>
            <v-menu location="bottom end">
              <template #activator="{ props: menu }">
                <v-btn v-bind="menu" icon size="x-small" variant="text" :aria-label="`${t('projects.actions')}: ${e.name}`" data-testid="experiment-menu"><EllipsisVertical :size="14" /></v-btn>
              </template>
              <v-list density="compact" class="tw:border tw:border-line tw:py-1" min-width="180">
                <v-list-item min-height="30" :title="t('studio.lifecycle.rename')" data-testid="experiment-rename" @click="emit('rename', e)" />
                <v-list-item min-height="30" :title="t('studio.lifecycle.duplicate')" data-testid="experiment-duplicate" @click="emit('duplicate', e)" />
                <v-divider class="tw:my-1" />
                <v-list-item min-height="30" :title="t('studio.lifecycle.delete')" base-color="error" data-testid="experiment-delete" @click="emit('remove', e)" />
              </v-list>
            </v-menu>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
  vertical-align: middle;
}
.tbl__row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.name {
  max-inline-size: 20rem;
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
/* names may be English inside an Arabic table: their own direction, aligned with the column */
:global(html[dir='rtl']) .name {
  text-align: right;
}
</style>
