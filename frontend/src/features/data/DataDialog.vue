<script setup lang="ts">
/** Data management (Phase 5), opened from the Settings dialog's storage entry: storage and safe cleanup, project
 * archives, backups, the offline basemap. Each tab is its own panel (reusable elsewhere). */
import { X } from '@lucide/vue'
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import ArchivePanel from '@/features/data/ArchivePanel.vue'
import BackupsPanel from '@/features/data/BackupsPanel.vue'
import BasemapPanel from '@/features/data/BasemapPanel.vue'
import StoragePanel from '@/features/data/StoragePanel.vue'
import '@/features/analysis/sheet.css'

const open = defineModel<boolean>({ default: false })
const { t } = useI18n()
const tab = ref<'storage' | 'archives' | 'backups' | 'basemap'>('storage')
</script>

<template>
  <v-dialog v-model="open" max-width="860" scrollable>
    <v-card class="tw:border tw:border-line" data-testid="data-dialog">
      <div class="tw:flex tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-4 tw:py-2.5">
        <h2 class="tw:text-sm tw:font-semibold">{{ t('data.title') }}</h2>
        <v-btn icon variant="text" size="small" :aria-label="t('common.close')" @click="open = false"><X :size="16" /></v-btn>
      </div>
      <v-tabs v-model="tab" density="compact" class="tw:border-b tw:border-line">
        <v-tab value="storage" data-testid="data-tab-storage">{{ t('data.tabs.storage') }}</v-tab>
        <v-tab value="archives" data-testid="data-tab-archives">{{ t('data.tabs.archives') }}</v-tab>
        <v-tab value="backups" data-testid="data-tab-backups">{{ t('data.tabs.backups') }}</v-tab>
        <v-tab value="basemap" data-testid="data-tab-basemap">{{ t('data.tabs.basemap') }}</v-tab>
      </v-tabs>
      <v-card-text class="tw:p-4">
        <StoragePanel v-if="tab === 'storage'" />
        <ArchivePanel v-else-if="tab === 'archives'" />
        <BackupsPanel v-else-if="tab === 'backups'" />
        <BasemapPanel v-else />
      </v-card-text>
    </v-card>
  </v-dialog>
</template>
