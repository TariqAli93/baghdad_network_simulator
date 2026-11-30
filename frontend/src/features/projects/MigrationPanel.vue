<script setup lang="ts">
/**
 * The legacy import (POST /api/v1/migration/import): its last report and a button to run it again. The import
 * runs on the server in the background; this panel follows it by polling its report (server events refresh the
 * projects, experiments and runs when it finishes). The import only reads the legacy files and is idempotent:
 * files imported before are skipped, changed runs are reported, never merged. Messages are the import's own
 * recorded English texts (identifiers and file paths are never translated).
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ChevronRight, DatabaseZap, FileWarning, LoaderCircle, TriangleAlert } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getGetImportQueryKey, getListImportsQueryKey, useGetImport, useListImports, useStartImport } from '@/api/generated/migration/migration'
import type { MigrationReport } from '@/api/generated/model'
import { getListProjectsQueryKey } from '@/api/generated/projects/projects'
import { ApiError } from '@/api/http'
import StateBlock from '@/components/StateBlock.vue'
import { entityOutcomes, migrationTotals, type MigrationTotals } from '@/features/projects/util'
import { stamp } from '@/lib/format'

const { t } = useI18n()
const queryClient = useQueryClient()

const imports = useListImports({ limit: 5 }, { query: { refetchInterval: (q) => (q.state.data?.[0]?.state === 'running' ? 1500 : false) } })
const latestId = computed(() => imports.data.value?.[0]?.migration_id ?? '')
const report = useGetImport(latestId, undefined, {
  query: {
    enabled: computed(() => !!latestId.value),
    refetchInterval: (q) => (q.state.data?.state === 'running' ? 1000 : false),
  },
})
const current = computed<MigrationReport | null>(() => (report.data.value && report.data.value.migration_id === latestId.value ? report.data.value : null))
const running = computed(() => current.value?.state === 'running' || imports.data.value?.[0]?.state === 'running')
const totals = computed<MigrationTotals | null>(() => (current.value ? migrationTotals(current.value) : null))
const entities = computed(() => (current.value ? entityOutcomes(current.value) : []))
const problem = ref<string | null>(null)

const start = useStartImport()
function run(): void {
  problem.value = null
  start.mutate(
    { data: { dry_run: false } },
    {
      onSuccess: () => void queryClient.invalidateQueries({ queryKey: getListImportsQueryKey() }),
      onError: (e) => {
        if (e instanceof ApiError && e.status === 409) {
          problem.value = t('projects.migration.alreadyRunning') // follow the running one
          void queryClient.invalidateQueries({ queryKey: getListImportsQueryKey() })
          return
        }
        problem.value = `${t('projects.migration.failedToStart')}: ${e instanceof Error ? e.message : String(e)}`
      },
    },
  )
}

// a finished import changed the database: projects, experiments and runs are read again
watch(
  () => current.value?.state,
  (now, before) => {
    if (before === 'running' && now && now !== 'running') {
      void queryClient.invalidateQueries({ queryKey: getListProjectsQueryKey() })
      void queryClient.invalidateQueries({ queryKey: getListImportsQueryKey() })
      void queryClient.invalidateQueries({ queryKey: getGetImportQueryKey(latestId.value) })
    }
  },
)

const COUNTS: (keyof MigrationTotals)[] = ['imported', 'updated', 'skipped', 'conflicts', 'unsupported', 'errors', 'missing', 'warnings']
const ATTENTION = new Set<keyof MigrationTotals>(['conflicts', 'unsupported', 'errors', 'missing', 'warnings'])
const lists = computed(() =>
  current.value
    ? [
        { id: 'conflicts', title: t('projects.migration.conflictsTitle'), items: current.value.conflicts.map((i) => ({ path: i.path, text: i.message })) },
        { id: 'unsupported', title: t('projects.migration.unsupportedTitle'), items: current.value.unsupported.map((i) => ({ path: i.path, text: i.message })) },
        { id: 'errors', title: t('projects.migration.errorsTitle'), items: current.value.errors.map((i) => ({ path: i.path, text: i.message })) },
        {
          id: 'missing',
          title: t('projects.migration.missingTitle'),
          items: current.value.missing_artifacts.map((a) => ({ path: a.path, text: a.what + (a.files_present.length ? ` (${a.files_present.join(', ')})` : '') })),
        },
        { id: 'warnings', title: t('projects.migration.warningsTitle'), items: current.value.warnings.map((w) => ({ path: null, text: w })) },
        { id: 'notes', title: t('projects.migration.notesTitle'), items: current.value.notes.map((n) => ({ path: null, text: n })) },
      ].filter((l) => l.items.length)
    : [],
)
const stateTag = computed(() => {
  const s = current.value?.state
  return s === 'completed' ? 'at-tag--ok' : s === 'running' ? 'at-tag--info' : s === 'failed' || s === 'interrupted' ? 'at-tag--bad' : ''
})
</script>

<template>
  <div class="mg">
    <StateBlock v-if="!imports.isLoading.value && !latestId" kind="empty" :title="t('projects.migration.none')" plain />
    <div v-else-if="current" class="mg__state">
      <span class="at-tag" :class="stateTag">{{ t(`projects.migration.state.${current.state}`) }}</span>
      <span v-if="current.dry_run" class="at-tag">{{ t('projects.migration.dryRun') }}</span>
      <span>{{ t('projects.migration.started') }} <bdi dir="ltr" class="num">{{ stamp(current.started_at) }}</bdi></span>
      <span v-if="current.seconds !== null"><bdi dir="ltr" class="num">{{ t('projects.migration.seconds', { s: current.seconds.toFixed(1) }) }}</bdi></span>
      <span v-if="running && current.phase">{{ t('projects.migration.phase') }} <bdi dir="ltr">{{ current.phase }}</bdi></span>
    </div>
    <StateBlock v-else kind="loading" :title="t('common.loading')" compact plain />

    <div class="mg__act">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="running || start.isPending.value" :aria-busy="start.isPending.value || running" @click="run">
        <LoaderCircle v-if="running || start.isPending.value" :size="14" class="at-spin" aria-hidden="true" />
        <DatabaseZap v-else :size="14" aria-hidden="true" />
        {{ running ? t('projects.migration.running') : t('projects.migration.run') }}
      </button>
    </div>
    <p v-if="problem" role="alert" class="at-note at-note--warn mg__line"><TriangleAlert :size="14" aria-hidden="true" />{{ problem }}</p>
    <p v-if="current?.error" role="alert" class="at-note at-note--bad"><bdi dir="ltr" lang="en">{{ current.error }}</bdi></p>

    <template v-if="current && totals">
      <dl class="mg__counts">
        <div v-for="k in COUNTS" :key="k" class="mg__count" :class="{ 'mg__count--warn': ATTENTION.has(k) && totals[k] }">
          <dt>{{ t(`projects.migration.counts.${k}`) }}</dt>
          <dd class="num"><bdi dir="ltr">{{ totals[k] }}</bdi></dd>
        </div>
      </dl>

      <details v-if="entities.length" class="mg__det">
        <summary><ChevronRight :size="14" class="mg__chev" aria-hidden="true" />{{ t('projects.migration.entities') }}</summary>
        <div class="tbl-wrap">
          <table class="at-table at-table--compact">
            <thead>
              <tr>
                <th>{{ t('projects.migration.entity') }}</th>
                <th class="num">{{ t('projects.migration.counts.imported') }}</th>
                <th class="num">{{ t('projects.migration.counts.updated') }}</th>
                <th class="num">{{ t('projects.migration.counts.skipped') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in entities" :key="e.entity">
                <td><bdi dir="ltr">{{ e.entity }}</bdi></td>
                <td class="num">{{ e.imported }}</td>
                <td class="num">{{ e.updated }}</td>
                <td class="num">{{ e.skipped }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <details v-for="l in lists" :key="l.id" class="mg__det" :open="l.id === 'conflicts' || l.id === 'errors'">
        <summary>
          <ChevronRight :size="14" class="mg__chev" aria-hidden="true" />
          <FileWarning v-if="l.id !== 'notes'" :size="14" class="mg__warn" aria-hidden="true" />{{ l.title }}
          <span class="num mg__n">{{ l.items.length }}</span>
        </summary>
        <ul class="mg__msgs" dir="ltr" lang="en">
          <li v-for="(item, i) in l.items" :key="i">
            <bdi v-if="item.path" class="mg__path">{{ item.path }}</bdi><span v-if="item.path">: </span>{{ item.text }}
          </li>
        </ul>
      </details>

      <p v-if="current.report_files.length" class="at-note">
        {{ t('projects.migration.report') }} <bdi dir="ltr" class="mg__path">{{ current.report_files[0] }}</bdi>
      </p>
      <p class="at-note">{{ t('projects.migration.recordedEnglish') }}</p>
    </template>
  </div>
</template>

<style scoped>
.mg {
  display: grid;
  gap: 12px;
}
.mg__state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 14px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.mg__act {
  display: flex;
}
.mg__line {
  display: flex;
  align-items: center;
  gap: 6px;
}
.mg__counts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(8.5rem, 1fr));
  max-inline-size: 48rem;
  margin: 0;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.mg__count {
  display: grid;
  gap: 2px;
  padding-block: 10px;
  padding-inline-end: 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.mg__count dt {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.mg__count dd {
  margin: 0;
  font-family: var(--font-display);
  font-size: 1.375rem;
  font-weight: 600;
  line-height: 1.15;
  color: rgb(var(--v-theme-ink));
}
.mg__count--warn dd {
  color: rgb(var(--v-theme-warning));
}
.mg__det summary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  cursor: pointer;
  list-style: none;
}
.mg__det summary::-webkit-details-marker {
  display: none;
}
.mg__det summary:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.mg__chev {
  transition: rotate 120ms ease-out;
}
[dir='rtl'] .mg__chev {
  rotate: 180deg;
}
.mg__det[open] .mg__chev {
  rotate: 90deg;
}
.mg__warn {
  color: rgb(var(--v-theme-warning));
}
.mg__n {
  color: rgb(var(--v-theme-ink-3));
}
.tbl-wrap {
  overflow-x: auto;
  margin-block-start: 6px;
}
.mg__msgs {
  display: grid;
  gap: 4px;
  margin: 6px 0 0;
  padding-inline-start: 22px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  overflow-wrap: anywhere;
}
.mg__path {
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
@media (prefers-reduced-motion: reduce) {
  .mg__chev {
    transition: none;
  }
}
</style>
