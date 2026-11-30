<script setup lang="ts">
/**
 * A project's saved experiments with the state of their simulations (GET /api/v1/jobs) and the legacy History's
 * actions: open in the Studio, run again (its selected carriers and coverage target), rename, duplicate, delete (to
 * .deleted/). Atlas's one table style; sortable by name, date, stations and runs. The actions are the parent's.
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

type Key = 'modified' | 'name' | 'stations' | 'runs'
const sortKey = ref<Key>('modified')
const sortDir = ref<SortDir>('desc')
function toggle(key: Key): void {
  if (sortKey.value === key) sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  else {
    sortKey.value = key
    sortDir.value = key === 'name' ? 'asc' : 'desc'
  }
}
const keyOf: Record<Key, (e: ExperimentSummary) => string | number> = {
  modified: (e) => e.modified_utc,
  name: (e) => e.name.toLowerCase(),
  stations: (e) => e.enabled_stations,
  runs: (e) => e.runs,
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
  sortRows(props.experiments, keyOf[sortKey.value], sortDir.value).map((e) => {
    const job = jobByExperiment.value.get(e.experiment_id) ?? null
    const state = experimentState(e, props.jobs)
    return { e, job, running: !!job && !FINISHED.has(job.execution), state, runReason: runAgainReason(e, state, t) }
  }),
)
function chips(e: ExperimentSummary) {
  return e.carriers.filter((c) => c.selected).map((c) => ({ ...c, color: carrierColor(props.colors, c.id, c.preset) }))
}
function ariaSort(key: Key): 'ascending' | 'descending' | 'none' {
  return sortKey.value === key ? (sortDir.value === 'asc' ? 'ascending' : 'descending') : 'none'
}
</script>

<template>
  <div class="tbl-wrap">
    <table class="at-table xt">
      <thead>
        <tr>
          <th :aria-sort="ariaSort('name')"><SortButton :label="t('projects.experiments.name')" :active="sortKey === 'name'" :dir="sortDir" @toggle="toggle('name')" /></th>
          <th :aria-sort="ariaSort('modified')"><SortButton :label="t('projects.experiments.modified')" :active="sortKey === 'modified'" :dir="sortDir" @toggle="toggle('modified')" /></th>
          <th class="num" :aria-sort="ariaSort('stations')" :title="t('projects.experiments.stationsHint')">
            <SortButton :label="t('projects.experiments.stations')" :active="sortKey === 'stations'" :dir="sortDir" @toggle="toggle('stations')" />
          </th>
          <th>{{ t('projects.carriersGhz') }}</th>
          <th class="xt__pb">{{ t('projects.profileBackend') }}</th>
          <th class="num" :aria-sort="ariaSort('runs')"><SortButton :label="t('projects.experiments.runs')" :active="sortKey === 'runs'" :dir="sortDir" @toggle="toggle('runs')" /></th>
          <th>{{ t('projects.experiments.state') }}</th>
          <th class="xt__acts"><span class="tw:sr-only">{{ t('projects.actions') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="{ e, job, running, state, runReason } in rows" :key="e.experiment_id" :data-experiment="e.experiment_id">
          <td class="xt__name">
            <bdi dir="auto" class="xt__title" :title="`${e.name} · ${e.experiment_id}`">{{ e.name }}</bdi>
            <bdi dir="ltr" class="xt__sub" :title="e.variant">{{ e.variant }}</bdi>
            <bdi dir="ltr" class="xt__sub xt__pb-inline">{{ e.profile }} · {{ e.backend }}</bdi>
          </td>
          <td><bdi dir="ltr" class="num">{{ stamp(e.modified_utc) }}</bdi></td>
          <td class="num"><bdi dir="ltr" :title="t('projects.experiments.stationsHint')">{{ e.enabled_stations }} / {{ e.stations }}</bdi></td>
          <td class="xt__car"><CarrierChips :carriers="chips(e)" /></td>
          <td class="xt__pb"><bdi dir="ltr" class="xt__mono">{{ e.profile }} · {{ e.backend }}</bdi></td>
          <td class="num">{{ e.runs }}</td>
          <td class="xt__state">
            <span :data-state="state" :class="`xt__st xt__st--${state}`">{{ t(`projects.experiments.states.${state}`) }}</span>
            <span v-if="job && running" class="xt__job xt__job--live" :title="job.job_id">
              <LoaderCircle :size="12" class="at-spin" aria-hidden="true" />
              {{ t(`job.${job.execution.toLowerCase()}`) }} · <bdi dir="ltr" class="num">{{ t('job.traces', { done: job.done, total: job.total }) }}</bdi>
            </span>
            <span v-else-if="job" class="xt__job" :class="{ 'xt__job--bad': job.execution === 'Failed' }" :title="job.job_id">
              {{ t('projects.experiments.lastJob', { state: t(`job.${job.execution.toLowerCase()}`) }) }}
            </span>
          </td>
          <td class="xt__acts">
            <div class="xt__btns">
              <button type="button" class="at-icon at-icon--sm" :aria-label="`${t('projects.openStudio')}: ${e.name}`" :title="t('projects.openStudio')" data-testid="experiment-open" @click="emit('open', e.experiment_id)">
                <ExternalLink :size="16" />
              </button>
              <ExplainedAction :reason="runReason">
                <button
                  type="button"
                  class="at-icon at-icon--sm"
                  :disabled="!!runReason || busy === `run:${e.experiment_id}`"
                  :aria-busy="busy === `run:${e.experiment_id}`"
                  :title="runReason ? undefined : t('projects.experiments.runAgainHint')"
                  :aria-label="`${t('projects.experiments.runAgain')}: ${e.name}`"
                  data-testid="experiment-run-again"
                  @click="emit('runAgain', e)"
                >
                  <LoaderCircle v-if="busy === `run:${e.experiment_id}`" :size="16" class="at-spin" />
                  <Play v-else :size="16" />
                </button>
              </ExplainedAction>
              <v-menu location="bottom end">
                <template #activator="{ props: menu }">
                  <button v-bind="menu" type="button" class="at-icon at-icon--sm" :aria-label="`${t('projects.actions')}: ${e.name}`" :title="t('projects.actions')" data-testid="experiment-menu">
                    <EllipsisVertical :size="16" />
                  </button>
                </template>
                <div class="at-pop">
                  <v-list density="compact" class="xt__menu">
                    <v-list-item :title="t('studio.lifecycle.rename')" data-testid="experiment-rename" @click="emit('rename', e)" />
                    <v-list-item :title="t('studio.lifecycle.duplicate')" data-testid="experiment-duplicate" @click="emit('duplicate', e)" />
                    <div class="at-pop__sep" role="separator" />
                    <v-list-item :title="t('studio.lifecycle.delete')" base-color="error" data-testid="experiment-delete" @click="emit('remove', e)" />
                  </v-list>
                </div>
              </v-menu>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.tbl-wrap {
  overflow-x: auto;
  overscroll-behavior-x: contain;
  container-type: inline-size;
}
/* narrower than the whole table (a 1366 px screen): profile and backend move under the variant */
.xt__pb-inline {
  display: none;
}
@container (max-width: 1080px) {
  .xt__pb {
    display: none;
  }
  .xt__pb-inline {
    display: block;
  }
}
.xt td {
  vertical-align: middle;
  white-space: nowrap;
}
.xt__name {
  max-inline-size: 15rem;
  white-space: normal;
}
.xt__title,
.xt__sub {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: start;
}
.xt__title {
  font-size: 0.875rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.xt__sub,
.xt__mono {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.xt__mono {
  color: rgb(var(--v-theme-ink-2));
}
.xt__state {
  white-space: normal;
}
.xt__st {
  display: block;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.xt__st--completed {
  color: rgb(var(--v-theme-success));
}
.xt__st--running,
.xt__st--queued {
  color: rgb(var(--v-theme-info));
}
.xt__job {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
}
.xt__job--live {
  color: rgb(var(--v-theme-info));
}
.xt__job--bad {
  color: rgb(var(--v-theme-error));
}
.xt__acts {
  inline-size: 1%;
}
.xt__btns {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}
.xt__menu {
  padding: 0;
  background: transparent;
}
.xt__car {
  min-inline-size: 9.5rem;
}
</style>
