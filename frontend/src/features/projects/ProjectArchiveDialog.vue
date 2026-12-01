<script setup lang="ts">
/**
 * Projects › Export and Projects › Import: the project archive panels (features/data) in a level-2 dialog. Export is
 * for the project selected on the screen; import checks the archive first and is refused on any conflict.
 */
import { X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ArchiveExport from '@/features/data/ArchiveExport.vue'
import ArchiveImport from '@/features/data/ArchiveImport.vue'

const props = defineProps<{ mode: 'export' | 'import' | null; area: string | null; projectId?: string | null }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const open = computed({ get: () => props.mode !== null, set: (v: boolean) => !v && emit('close') })
const title = computed(() => (props.mode === 'export' ? t('projects.exportTitle') : t('projects.importTitle')))
</script>

<template>
  <v-dialog v-model="open" max-width="620" scrollable :aria-label="title">
    <div class="at-dialog pad" :data-testid="`project-${mode}-dialog`">
      <div class="at-dialog__head">
        <h2 class="at-dialog__title">{{ title }}</h2>
        <button type="button" class="at-icon at-icon--sm" :aria-label="t('common.close')" :title="t('common.close')" @click="emit('close')"><X :size="17" /></button>
      </div>
      <p v-if="mode === 'export' && area" class="pad__subject"><bdi dir="ltr">{{ area }}</bdi></p>
      <div class="pad__body">
        <ArchiveExport v-if="mode === 'export'" :area="area" :project-id="projectId" />
        <ArchiveImport v-else-if="mode === 'import'" />
      </div>
    </div>
  </v-dialog>
</template>

<style scoped>
.pad {
  max-block-size: calc(100dvh - 48px);
  overflow: hidden;
  grid-template-rows: auto auto minmax(0, 1fr);
}
.pad__subject {
  margin-block-start: -8px;
  font-size: 0.875rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.pad__body {
  min-block-size: 0;
  overflow: auto;
  margin-inline: -4px;
  padding-inline: 4px;
}
</style>
