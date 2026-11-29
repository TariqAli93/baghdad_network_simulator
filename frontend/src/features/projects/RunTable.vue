<script setup lang="ts">
/**
 * A project's runs as their own manifests describe them (GET /api/v1/runs): classification from the backend,
 * invalid runs flagged with the recorded reason. Nothing is recomputed. The legacy History's actions: view in the
 * Studio, open as an experiment (the core rebuilds its design or says why not), the printable report, and a selection
 * of two or more runs to compare (the parent opens Analysis with them).
 */
import { Eye, FileText, FolderOpen, TriangleAlert } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { ExperimentSummary, RunListItem } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import CarrierChips from '@/features/projects/CarrierChips.vue'
import { reopenable, reportUrl } from '@/features/projects/history'
import { reopenReason, viewReason } from '@/features/projects/reasons'
import SortButton from '@/features/projects/SortButton.vue'
import { carrierColor, sortRows, type SortDir } from '@/features/projects/util'
import { stamp } from '@/lib/format'

const props = defineProps<{ runs: RunListItem[]; colors: Record<string, string> | undefined; experiments: ExperimentSummary[]; lang: string; busy?: string | null }>()
const emit = defineEmits<{ view: [run: RunListItem]; reopen: [run: RunListItem] }>()
const selected = defineModel<string[]>('selected', { default: () => [] })
const { t, te } = useI18n()

function toggle(id: string, on: boolean): void {
  selected.value = on ? [...new Set([...selected.value, id])] : selected.value.filter((x) => x !== id)
}

const sortDir = ref<SortDir>('desc')
const rows = computed(() => sortRows(props.runs, (r) => r.created_utc, sortDir.value))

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
  <div class="tw:overflow-x-auto">
    <table class="tbl tw:w-full tw:text-xs">
      <thead class="tw:bg-surface-variant tw:text-ink-2">
        <tr>
          <th class="tw:ps-3 tw:pe-0 tw:py-1.5"><span class="tw:sr-only">{{ t('projects.runs.select') }}</span></th>
          <th class="tw:ps-1 tw:pe-2 tw:py-1.5 tw:text-start" :aria-sort="sortDir === 'asc' ? 'ascending' : 'descending'">
            <SortButton :label="t('projects.runs.created')" active :dir="sortDir" @toggle="sortDir = sortDir === 'asc' ? 'desc' : 'asc'" />
          </th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.runs.kind') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.runs.experiment') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.carriersGhz') }}</th>
          <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('projects.runs.stations') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.runs.classification') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.profileBackend') }} <span class="tw:font-normal tw:text-ink-3">· {{ t('projects.runs.generation') }}</span></th>
          <th class="tw:pe-3 tw:ps-2"><span class="tw:sr-only">{{ t('projects.actions') }}</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.run_id" class="tbl__row" :class="{ 'tbl__row--invalid': r.invalid }" :data-run="r.run_id">
          <td class="tw:ps-3 tw:pe-0">
            <input
              type="checkbox"
              class="tw:size-3.5 tw:accent-primary"
              :checked="selected.includes(r.run_id)"
              :aria-label="`${t('projects.runs.select')}: ${stamp(r.created_utc)}`"
              data-testid="run-select"
              @change="(ev) => toggle(r.run_id, (ev.target as HTMLInputElement).checked)"
            />
          </td>
          <td class="tw:ps-1 tw:pe-2 tw:py-1.5">
            <span class="tw:inline-flex tw:items-center tw:gap-1.5">
              <v-tooltip v-if="r.invalid" :text="`${t('projects.runs.invalid')}: ${r.invalid_reason ?? '—'}`" max-width="420">
                <template #activator="{ props: tip }">
                  <span v-bind="tip" tabindex="0" class="tw:inline-flex tw:text-warn" :aria-label="`${t('projects.runs.invalid')}: ${r.invalid_reason ?? ''}`"><TriangleAlert :size="13" /></span>
                </template>
              </v-tooltip>
              <bdi dir="ltr" class="num" :title="r.run_id">{{ stamp(r.created_utc) }}</bdi>
            </span>
          </td>
          <td class="tw:px-2">{{ kind(r.kind) }}</td>
          <td class="tw:px-2">
            <div v-if="r.experiment_name" class="exp tw:truncate" dir="auto" :title="r.experiment_name">{{ r.experiment_name }}</div>
            <div v-else class="tw:text-2xs tw:text-ink-3">{{ t('projects.runs.script') }}</div>
          </td>
          <td class="tw:px-2"><CarrierChips :carriers="chips(r)" /></td>
          <td class="tw:px-2 tw:text-end"><span class="num">{{ r.stations }}</span></td>
          <td class="tw:px-2">
            <span class="cls tw:inline-flex tw:max-w-full tw:items-center tw:gap-1.5">
              <ClassificationBadge :result="r.classification.result" :label="r.classification.label" />
              <span v-if="r.invalid" class="tw:text-2xs tw:font-medium tw:text-warn">{{ t('projects.runs.invalidShort') }}</span>
            </span>
          </td>
          <td class="tw:px-2 tw:py-1">
            <bdi dir="ltr" class="mono tw:block tw:text-2xs!">{{ r.profile ?? '—' }} · {{ r.backend }}</bdi>
            <bdi dir="ltr" class="mono tw:block tw:text-2xs! tw:text-ink-3" :title="`${t('projects.runs.generation')}: ${r.manifest_generation}`">{{ r.manifest_generation }}</bdi>
          </td>
          <td class="tw:pe-3 tw:ps-2 tw:text-end">
            <ExplainedAction :reason="viewReason(r, t)">
              <v-btn
                icon
                size="x-small"
                variant="text"
                color="primary"
                :disabled="r.kind === 'antenna_placement'"
                :aria-label="`${t('projects.runs.view')}: ${stamp(r.created_utc)}`"
                :title="t('projects.runs.view')"
                data-testid="run-view"
                @click="emit('view', r)"
              >
                <Eye :size="14" />
              </v-btn>
            </ExplainedAction>
            <ExplainedAction :reason="reopenReason(r, t)">
              <v-btn
                icon
                size="x-small"
                variant="text"
                :disabled="!reopenable(r)"
                :loading="busy === `reopen:${r.run_id}`"
                :aria-label="`${t('projects.runs.reopen')}: ${stamp(r.created_utc)}`"
                :title="t('projects.runs.reopen')"
                data-testid="run-reopen"
                @click="emit('reopen', r)"
              >
                <FolderOpen :size="14" />
              </v-btn>
            </ExplainedAction>
            <v-btn
              icon
              size="x-small"
              variant="text"
              :href="reportUrl(r.run_id, lang)"
              target="_blank"
              rel="noopener"
              :aria-label="`${t('projects.runs.report')}: ${stamp(r.created_utc)}`"
              :title="t('projects.runs.report')"
              data-testid="run-report"
            >
              <FileText :size="14" />
            </v-btn>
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
.tbl__row--invalid {
  background: rgba(var(--v-theme-warning), 0.05);
}
.exp {
  max-inline-size: 15rem;
}
.cls {
  max-inline-size: 15rem;
}
/* names may be English inside an Arabic table: their own direction, aligned with the column */
:global(html[dir='rtl']) .exp {
  text-align: right;
}
</style>
