<script setup lang="ts">
/**
 * Run folders without a manifest (GET /api/v1/runs/incomplete): listed as found, never reconstructed. Without
 * a manifest a folder does not record its study area, so the list is the same for every project.
 */
import { FileWarning } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { IncompleteRun } from '@/api/generated/model'

defineProps<{ folders: IncompleteRun[] }>()
const { t } = useI18n()
</script>

<template>
  <div class="tw:overflow-x-auto">
    <table class="tbl tw:w-full tw:text-xs">
      <thead class="tw:bg-surface-variant tw:text-ink-2">
        <tr>
          <th class="tw:ps-3 tw:pe-2 tw:py-1.5 tw:text-start tw:font-medium">{{ t('projects.incomplete.folder') }}</th>
          <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('projects.incomplete.files') }}</th>
          <th class="tw:pe-3 tw:ps-2 tw:text-start tw:font-medium">{{ t('projects.incomplete.state') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="f in folders" :key="f.path" class="tbl__row">
          <td class="tw:ps-3 tw:pe-2 tw:py-1.5">
            <bdi dir="ltr" class="mono folder tw:block tw:truncate tw:text-2xs!" :title="f.path">{{ f.run_id }}</bdi>
          </td>
          <td class="files tw:px-2 tw:py-1">
            <bdi dir="ltr" class="mono tw:text-2xs! tw:text-ink-2" :title="f.files_present.join('\n')">
              {{ f.files_present.length ? f.files_present.join(', ') : '—' }}
            </bdi>
          </td>
          <td class="tw:pe-3 tw:ps-2">
            <span class="tw:inline-flex tw:items-center tw:gap-1 tw:text-2xs tw:text-warn" :title="f.note ?? ''">
              <FileWarning :size="13" aria-hidden="true" />{{ t('projects.incomplete.missingManifest') }}
            </span>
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
.folder {
  max-inline-size: 30rem;
}
.tbl td.files {
  white-space: normal;
  min-inline-size: 12rem;
}
</style>
