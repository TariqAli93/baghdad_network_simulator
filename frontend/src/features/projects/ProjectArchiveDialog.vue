<script setup lang="ts">
/**
 * Projects › Export and Projects › Import: the project archive panels (features/data) in a dialog. Export is for the
 * project selected on the screen; import checks the archive first and is refused on any conflict.
 */
import { X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ArchiveExport from '@/features/data/ArchiveExport.vue'
import ArchiveImport from '@/features/data/ArchiveImport.vue'
import '@/features/analysis/sheet.css'

const props = defineProps<{ mode: 'export' | 'import' | null; area: string | null }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const open = computed({ get: () => props.mode !== null, set: (v: boolean) => !v && emit('close') })
</script>

<template>
  <v-dialog v-model="open" max-width="620" scrollable>
    <v-card class="tw:border tw:border-line" :data-testid="`project-${mode}-dialog`">
      <div class="tw:flex tw:items-center tw:justify-between tw:gap-3 tw:border-b tw:border-line tw:px-4 tw:py-2.5">
        <h2 class="tw:min-w-0 tw:truncate tw:text-sm tw:font-semibold">
          {{ mode === 'export' ? t('data.archives.export') : t('data.archives.import') }}
          <bdi v-if="mode === 'export' && area" dir="ltr" class="mono tw:font-normal tw:text-ink-2">· {{ area }}</bdi>
        </h2>
        <v-btn icon variant="text" size="small" :aria-label="t('common.close')" @click="emit('close')"><X :size="16" /></v-btn>
      </div>
      <v-card-text class="tw:p-4">
        <ArchiveExport v-if="mode === 'export'" :area="area" />
        <ArchiveImport v-else-if="mode === 'import'" />
      </v-card-text>
    </v-card>
  </v-dialog>
</template>
