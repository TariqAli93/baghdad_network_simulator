<script setup lang="ts">
/**
 * The legacy import (POST /api/v1/migration/import): its last report and a button to run it again. The import
 * runs on the server in the background; this panel follows it by polling its report (server events refresh the
 * projects, experiments and runs when it finishes). The import only reads the legacy files and is idempotent:
 * files imported before are skipped, changed runs are reported, never merged. Messages are the import's own
 * recorded English texts (identifiers and file paths are never translated).
 */
import { useQueryClient } from '@tanstack/vue-query'
import { DatabaseZap, FileWarning, TriangleAlert } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getGetImportQueryKey, getListImportsQueryKey, useGetImport, useListImports, useStartImport } from '@/api/generated/migration/migration'
import type { MigrationReport } from '@/api/generated/model'
import { getListProjectsQueryKey } from '@/api/generated/projects/projects'
import { ApiError } from '@/api/http'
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
</script>

<template>
  <div class="tw:px-4">
    <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-2">
      <p v-if="!imports.isLoading.value && !latestId" class="tw:min-w-0 tw:flex-1 tw:basis-[24rem] tw:text-xs tw:text-ink-2">{{ t('projects.migration.none') }}</p>
      <div v-else-if="current" class="tw:flex tw:min-w-0 tw:flex-1 tw:flex-wrap tw:items-center tw:gap-x-2 tw:gap-y-1 tw:text-2xs tw:text-ink-2">
        <span class="state" :class="`state--${current.state}`">{{ t(`projects.migration.state.${current.state}`) }}</span>
        <span v-if="current.dry_run" class="state">{{ t('projects.migration.dryRun') }}</span>
        <span>{{ t('projects.migration.started') }}: <bdi dir="ltr" class="num">{{ stamp(current.started_at) }}</bdi></span>
        <span v-if="current.seconds !== null">· <bdi dir="ltr" class="num">{{ t('projects.migration.seconds', { s: current.seconds.toFixed(1) }) }}</bdi></span>
        <span v-if="running && current.phase">· {{ t('projects.migration.phase') }}: <bdi dir="ltr" class="mono">{{ current.phase }}</bdi></span>
      </div>
      <p v-else class="tw:flex-1 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <v-btn variant="outlined" :prepend-icon="DatabaseZap" :loading="start.isPending.value" :disabled="running" @click="run">
        {{ running ? t('projects.migration.running') : t('projects.migration.run') }}
      </v-btn>
    </div>
    <v-progress-linear v-if="running" indeterminate color="primary" class="tw:mt-2" :aria-label="t('projects.migration.running')" />
    <p v-if="problem" role="alert" class="tw:mt-2 tw:flex tw:items-center tw:gap-1.5 tw:text-2xs tw:text-warn">
      <TriangleAlert :size="13" aria-hidden="true" />{{ problem }}
    </p>
    <p v-if="current?.error" role="alert" class="tw:mt-2 tw:text-2xs tw:text-bad">
      <bdi dir="ltr" lang="en" class="mono">{{ current.error }}</bdi>
    </p>

    <template v-if="current && totals">
      <dl class="counts tw:mt-3 tw:grid tw:gap-x-6 tw:gap-y-2">
        <div v-for="k in COUNTS" :key="k" class="tw:min-w-0">
          <dt class="tw:truncate tw:text-2xs tw:text-ink-3">{{ t(`projects.migration.counts.${k}`) }}</dt>
          <dd class="num tw:text-sm tw:font-semibold" :class="ATTENTION.has(k) && totals[k] ? 'tw:text-warn' : 'tw:text-ink'">
            <bdi dir="ltr">{{ totals[k] }}</bdi>
          </dd>
        </div>
      </dl>

      <details v-if="entities.length" class="tw:mt-3">
        <summary class="tw:cursor-pointer tw:text-2xs tw:font-medium tw:text-ink-2">{{ t('projects.migration.entities') }}</summary>
        <div class="tw:mt-1 tw:overflow-x-auto">
          <table class="tbl tw:w-full tw:text-2xs">
            <thead class="tw:bg-surface-variant tw:text-ink-2">
              <tr>
                <th class="tw:ps-2 tw:pe-2 tw:py-1 tw:text-start tw:font-medium">{{ t('projects.migration.entity') }}</th>
                <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('projects.migration.counts.imported') }}</th>
                <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('projects.migration.counts.updated') }}</th>
                <th class="tw:pe-2 tw:ps-2 tw:text-end tw:font-medium">{{ t('projects.migration.counts.skipped') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in entities" :key="e.entity">
                <td class="tw:ps-2 tw:pe-2 tw:py-0.5"><bdi dir="ltr" class="mono">{{ e.entity }}</bdi></td>
                <td class="num tw:px-2 tw:text-end">{{ e.imported }}</td>
                <td class="num tw:px-2 tw:text-end">{{ e.updated }}</td>
                <td class="num tw:pe-2 tw:ps-2 tw:text-end">{{ e.skipped }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <details v-for="l in lists" :key="l.id" class="tw:mt-2" :open="l.id === 'conflicts' || l.id === 'errors'">
        <summary class="tw:cursor-pointer tw:text-2xs tw:font-medium tw:text-ink-2">
          <FileWarning v-if="l.id !== 'notes'" :size="12" class="tw:me-1 tw:inline tw:text-warn" aria-hidden="true" />{{ l.title }}
          <span class="num tw:text-ink-3">({{ l.items.length }})</span>
        </summary>
        <ul class="tw:mt-1 tw:grid tw:list-none tw:gap-1 tw:ps-4 tw:text-2xs tw:text-ink-2" dir="ltr" lang="en">
          <li v-for="(item, i) in l.items" :key="i" class="msg">
            <bdi v-if="item.path" class="mono tw:text-ink-3">{{ item.path }}</bdi><span v-if="item.path">: </span>{{ item.text }}
          </li>
        </ul>
      </details>

      <p v-if="current.report_files.length" class="tw:mt-2 tw:text-2xs tw:text-ink-3">
        {{ t('projects.migration.report') }}: <bdi dir="ltr" class="mono tw:break-all">{{ current.report_files[0] }}</bdi>
      </p>
      <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('projects.migration.recordedEnglish') }}</p>
    </template>
  </div>
</template>

<style scoped>
dd {
  margin: 0;
}
.counts {
  grid-template-columns: repeat(auto-fill, minmax(7.5rem, 1fr));
  max-inline-size: 44rem;
}
.state {
  display: inline-flex;
  align-items: center;
  border-radius: 3px;
  padding: 0 6px;
  line-height: 1.125rem;
  border: 1px solid rgb(var(--v-theme-border));
}
.state--completed {
  color: rgb(var(--v-theme-success));
  border-color: rgb(var(--v-theme-success) / 0.4);
}
.state--running {
  color: rgb(var(--v-theme-primary));
  border-color: rgb(var(--v-theme-primary) / 0.45);
}
.state--failed,
.state--interrupted {
  color: rgb(var(--v-theme-error));
  border-color: rgb(var(--v-theme-error) / 0.45);
}
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
}
.msg {
  overflow-wrap: anywhere;
  text-align: start;
}
</style>
