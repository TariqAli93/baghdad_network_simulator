<script setup lang="ts">
/**
 * A project's runs as their own manifests describe them (GET /api/v1/runs): the classification from the backend (by
 * its exact result code), invalid runs flagged with the recorded reason. Nothing is recomputed. The legacy History's
 * actions: view in the Studio, open as an experiment (the core rebuilds its design or says why not), the printable
 * report, and a selection of two or more runs to compare (the parent opens Analysis with them). Atlas's one table
 * style; sortable by date, experiment, stations and classification; the selection boxes stay visible, with "all".
 */
import { Eye, FileText, FolderOpen, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ExperimentSummary, RunListItem } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import CarrierChips from '@/features/projects/CarrierChips.vue'
import { reportUrl } from '@/features/projects/history'
import { reopenReason, viewReason } from '@/features/projects/reasons'
import SortButton from '@/features/projects/SortButton.vue'
import { carrierColor, sortRows, type SortDir } from '@/features/projects/util'
import { stamp } from '@/lib/format'

// `referenced`: runs shown in the project that belong to another one (a duplicated project's source; Task 05)
const props = defineProps<{ runs: RunListItem[]; colors: Record<string, string> | undefined; experiments: ExperimentSummary[]; lang: string; busy?: string | null; referenced?: ReadonlySet<string> }>()
const emit = defineEmits<{ view: [run: RunListItem]; reopen: [run: RunListItem] }>()
const selected = defineModel<string[]>('selected', { default: () => [] })
const { t, te } = useI18n()

type Key = 'created' | 'experiment' | 'stations' | 'classification'
const sortKey = ref<Key>('created')
const sortDir = ref<SortDir>('desc')
function toggle(key: Key): void {
  if (sortKey.value === key) sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
  else {
    sortKey.value = key
    sortDir.value = key === 'experiment' || key === 'classification' ? 'asc' : 'desc'
  }
}
const keyOf: Record<Key, (r: RunListItem) => string | number | null> = {
  created: (r) => r.created_utc,
  experiment: (r) => r.experiment_name?.toLowerCase() ?? null,
  stations: (r) => r.stations,
  classification: (r) => r.classification.result ?? null,
}
const rows = computed(() => sortRows(props.runs, keyOf[sortKey.value], sortDir.value))
function ariaSort(key: Key): 'ascending' | 'descending' | 'none' {
  return sortKey.value === key ? (sortDir.value === 'asc' ? 'ascending' : 'descending') : 'none'
}

function toggleRun(id: string, on: boolean): void {
  selected.value = on ? [...new Set([...selected.value, id])] : selected.value.filter((x) => x !== id)
}
const allOn = computed(() => props.runs.length > 0 && props.runs.every((r) => selected.value.includes(r.run_id)))
const someOn = computed(() => !allOn.value && props.runs.some((r) => selected.value.includes(r.run_id)))
/** a click on the row (not on one of its controls) toggles its selection, as its box does */
function onRow(e: MouseEvent, id: string): void {
  if ((e.target as HTMLElement).closest('button, a, input, [tabindex]')) return
  toggleRun(id, !selected.value.includes(id))
}
function toggleAll(on: boolean): void {
  selected.value = on ? rows.value.map((r) => r.run_id) : []
}

// a run's carriers carry no preset: take it from the experiment the run was made from, when there is one
const presets = computed(() => {
  const out = new Map<string, Map<string, string | null | undefined>>()
  for (const e of props.experiments) out.set(e.experiment_id, new Map(e.carriers.map((c) => [c.id, c.preset])))
  return out
})
function chips(r: RunListItem) {
  const p = r.experiment_id ? presets.value.get(r.experiment_id) : undefined
  return r.carriers.map((c) => ({ ...c, color: carrierColor(props.colors, c.id, p?.get(c.id)) }))
}
function kind(k: string): string {
  return te(`projects.runs.kinds.${k}`) ? t(`projects.runs.kinds.${k}`) : k
}
</script>

<template>
  <div class="tbl-wrap">
    <table class="at-table rt">
      <thead>
        <tr>
          <th class="rt__sel">
            <input
              type="checkbox"
              class="rt__box"
              :checked="allOn"
              :indeterminate.prop="someOn"
              :disabled="!runs.length"
              :aria-label="t('projects.runs.selectAll')"
              :title="t('projects.runs.selectAll')"
              data-testid="run-select-all"
              @change="(ev) => toggleAll((ev.target as HTMLInputElement).checked)"
            />
          </th>
          <th :aria-sort="ariaSort('created')"><SortButton :label="t('projects.runs.created')" :active="sortKey === 'created'" :dir="sortDir" @toggle="toggle('created')" /></th>
          <th :aria-sort="ariaSort('experiment')"><SortButton :label="t('projects.runs.experiment')" :active="sortKey === 'experiment'" :dir="sortDir" @toggle="toggle('experiment')" /></th>
          <th>{{ t('projects.carriersGhz') }}</th>
          <th class="num" :aria-sort="ariaSort('stations')"><SortButton :label="t('projects.runs.stations')" :active="sortKey === 'stations'" :dir="sortDir" @toggle="toggle('stations')" /></th>
          <th :aria-sort="ariaSort('classification')"><SortButton :label="t('projects.runs.classification')" :active="sortKey === 'classification'" :dir="sortDir" @toggle="toggle('classification')" /></th>
          <th class="rt__pb">{{ t('projects.profileBackend') }}</th>
          <th class="rt__acts"><span class="tw:sr-only">{{ t('projects.actions') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.run_id" class="rt__row" :class="{ 'rt__row--invalid': r.invalid, on: selected.includes(r.run_id) }" :data-run="r.run_id" @click="onRow($event, r.run_id)">
          <td class="rt__sel">
            <input
              type="checkbox"
              class="rt__box"
              :checked="selected.includes(r.run_id)"
              :aria-label="`${t('projects.runs.select')}: ${stamp(r.created_utc)}`"
              data-testid="run-select"
              @change="(ev) => toggleRun(r.run_id, (ev.target as HTMLInputElement).checked)"
            />
          </td>
          <td>
            <span class="rt__when">
              <v-tooltip v-if="r.invalid" :text="`${t('projects.runs.invalid')}: ${r.invalid_reason ?? '—'}`" max-width="420">
                <template #activator="{ props: tip }">
                  <span v-bind="tip" tabindex="0" class="rt__invalid" :aria-label="`${t('projects.runs.invalid')}: ${r.invalid_reason ?? ''}`"><TriangleAlert :size="14" /></span>
                </template>
              </v-tooltip>
              <bdi dir="ltr" class="num" :title="r.run_id">{{ stamp(r.created_utc) }}</bdi>
              <span v-if="referenced?.has(r.run_id)" class="at-tag" :title="t('projects.runs.referencedHint')" data-testid="run-referenced">{{ t('projects.runs.referenced') }}</span>
            </span>
          </td>
          <td class="rt__exp">
            <bdi v-if="r.experiment_name" dir="auto" class="rt__title" :title="r.experiment_name">{{ r.experiment_name }}</bdi>
            <span v-else class="rt__title rt__title--quiet">{{ t('projects.runs.script') }}</span>
            <span class="rt__sub">{{ kind(r.kind) }}<span class="rt__pb-inline"> · <bdi dir="ltr">{{ r.profile ?? '—' }} · {{ r.backend }}</bdi></span></span>
          </td>
          <td class="rt__car"><CarrierChips :carriers="chips(r)" /></td>
          <td class="num">{{ r.stations }}</td>
          <td>
            <span class="rt__cls">
              <ClassificationBadge :result="r.classification.result" :label="r.classification.label" />
              <span v-if="r.invalid" class="at-tag at-tag--warn">{{ t('projects.runs.invalidShort') }}</span>
            </span>
          </td>
          <td class="rt__pb">
            <bdi dir="ltr" class="rt__mono">{{ r.profile ?? '—' }} · {{ r.backend }}</bdi>
            <bdi dir="ltr" class="rt__sub" :title="`${t('projects.runs.generation')}: ${r.manifest_generation}`">{{ r.manifest_generation }}</bdi>
          </td>
          <td class="rt__acts">
            <div class="rt__btns">
              <ExplainedAction :reason="viewReason(r, t)">
                <button type="button" class="at-icon at-icon--sm" :disabled="!!viewReason(r, t)" :aria-label="`${t('projects.runs.view')}: ${stamp(r.created_utc)}`" :title="viewReason(r, t) ? undefined : t('projects.runs.view')" data-testid="run-view" @click="emit('view', r)">
                  <Eye :size="16" />
                </button>
              </ExplainedAction>
              <ExplainedAction :reason="reopenReason(r, t)">
                <button
                  type="button"
                  class="at-icon at-icon--sm"
                  :disabled="!!reopenReason(r, t) || busy === `reopen:${r.run_id}`"
                  :aria-busy="busy === `reopen:${r.run_id}`"
                  :aria-label="`${t('projects.runs.reopen')}: ${stamp(r.created_utc)}`"
                  :title="reopenReason(r, t) ? undefined : t('projects.runs.reopen')"
                  data-testid="run-reopen"
                  @click="emit('reopen', r)"
                >
                  <LoaderCircle v-if="busy === `reopen:${r.run_id}`" :size="16" class="at-spin" />
                  <FolderOpen v-else :size="16" />
                </button>
              </ExplainedAction>
              <a class="at-icon at-icon--sm" :href="reportUrl(r.run_id, lang)" target="_blank" rel="noopener" :aria-label="`${t('projects.runs.report')}: ${stamp(r.created_utc)}`" :title="t('projects.runs.report')" data-testid="run-report">
                <FileText :size="16" />
              </a>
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
/* narrower than the whole table (a 1366 px screen): profile and backend move under the experiment */
.rt__pb-inline {
  display: none;
}
@container (max-width: 1080px) {
  .rt__pb {
    display: none;
  }
  .rt__pb-inline {
    display: inline;
  }
  /* the experiment's name truncates sooner (its full name is the title), so the table fits without scrolling */
  .at-table .rt__exp {
    max-inline-size: 11rem;
  }
}
.rt__row {
  cursor: pointer;
}
.rt td {
  vertical-align: middle;
  white-space: nowrap;
}
/* the selection boxes are always visible (bulk compare); 16 px with a 32 px cell as their target */
.rt__sel {
  inline-size: 32px;
  padding-inline-end: 0;
}
.rt__box {
  inline-size: 16px;
  block-size: 16px;
  margin: 0;
  vertical-align: middle;
  accent-color: rgb(var(--v-theme-primary));
  cursor: pointer;
}
.rt__when {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.rt__invalid {
  display: inline-flex;
  color: rgb(var(--v-theme-warning));
  border-radius: 4px;
}
.rt__row--invalid td {
  background: rgba(var(--v-theme-warning), 0.05);
}
.rt__exp {
  max-inline-size: 16rem;
}
.rt__title,
.rt__sub {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: start;
}
.rt__title {
  color: rgb(var(--v-theme-ink));
}
.rt__title--quiet {
  color: rgb(var(--v-theme-ink-3));
}
.rt__sub {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  font-variant-numeric: tabular-nums;
}
.rt__mono {
  display: block;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.rt__cls {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-inline-size: 17rem;
}
.rt__acts {
  inline-size: 1%;
}
.rt__btns {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 2px;
}
.rt__car {
  min-inline-size: 9.5rem;
}
</style>
