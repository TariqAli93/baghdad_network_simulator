<script setup lang="ts">
/**
 * Run folders without a manifest (GET /api/v1/runs/incomplete): listed as found, never reconstructed. Without a
 * manifest a folder does not record its study area, so the list is the same for every project.
 */
import { FileWarning } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { IncompleteRun } from '@/api/generated/model'

defineProps<{ folders: IncompleteRun[] }>()
const { t } = useI18n()
</script>

<template>
  <div class="tbl-wrap">
    <table class="at-table ir">
      <thead>
        <tr>
          <th>{{ t('projects.incomplete.folder') }}</th>
          <th>{{ t('projects.incomplete.files') }}</th>
          <th>{{ t('projects.incomplete.state') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="f in folders" :key="f.path">
          <td><bdi dir="ltr" class="ir__id" :title="f.path">{{ f.run_id }}</bdi></td>
          <td class="ir__files">
            <bdi dir="ltr" :title="f.files_present.join('\n')">{{ f.files_present.length ? f.files_present.join(', ') : '—' }}</bdi>
          </td>
          <td>
            <span class="ir__state" :title="f.note ?? ''"><FileWarning :size="14" aria-hidden="true" />{{ t('projects.incomplete.missingManifest') }}</span>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.tbl-wrap {
  overflow-x: auto;
}
.ir td {
  vertical-align: top;
}
.ir__id {
  display: block;
  max-inline-size: 28rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.ir__files {
  min-inline-size: 12rem;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  overflow-wrap: anywhere;
}
.ir__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-warning));
  white-space: nowrap;
}
</style>
