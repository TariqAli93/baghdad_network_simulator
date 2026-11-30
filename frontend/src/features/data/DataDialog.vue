<script setup lang="ts">
/**
 * Data management (Phase 5), opened from the Settings dialog's storage entry: storage and safe cleanup, project
 * archives, backups, the offline basemap. Atlas's level-2 dialog laid out like a Folio page: an index of the four
 * pages at the reading start (a vertical tab list: arrows, Home, End), the chosen page beside it. Each page is its own
 * panel (reusable elsewhere).
 */
import { DatabaseBackup, FileArchive, HardDrive, Map as MapIcon, X } from '@lucide/vue'
import { ref, type Component } from 'vue'
import { useI18n } from 'vue-i18n'

import ArchivePanel from '@/features/data/ArchivePanel.vue'
import BackupsPanel from '@/features/data/BackupsPanel.vue'
import BasemapPanel from '@/features/data/BasemapPanel.vue'
import StoragePanel from '@/features/data/StoragePanel.vue'

type Tab = 'storage' | 'archives' | 'backups' | 'basemap'
const open = defineModel<boolean>({ default: false })
const { t } = useI18n()
const tab = ref<Tab>('storage')
const TABS: { id: Tab; icon: Component }[] = [
  { id: 'storage', icon: HardDrive },
  { id: 'archives', icon: FileArchive },
  { id: 'backups', icon: DatabaseBackup },
  { id: 'basemap', icon: MapIcon },
]
const list = ref<HTMLElement | null>(null)

function onKey(e: KeyboardEvent): void {
  const i = TABS.findIndex((x) => x.id === tab.value)
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : null
  if (next === null) return
  e.preventDefault()
  tab.value = TABS[(next + TABS.length) % TABS.length]!.id
  requestAnimationFrame(() => list.value?.querySelector<HTMLElement>('[aria-selected="true"]')?.focus())
}
</script>

<template>
  <v-dialog v-model="open" max-width="980" scrollable :aria-label="t('data.title')">
    <div class="at-dialog dd" data-testid="data-dialog">
      <div class="at-dialog__head">
        <h2 class="at-dialog__title">{{ t('data.title') }}</h2>
        <button type="button" class="at-icon at-icon--sm" :aria-label="t('common.close')" :title="t('common.close')" @click="open = false"><X :size="17" /></button>
      </div>
      <div class="dd__body">
        <div ref="list" class="dd__tabs" role="tablist" aria-orientation="vertical" :aria-label="t('data.title')" @keydown="onKey">
          <button
            v-for="x in TABS"
            :id="`data-tab-${x.id}`"
            :key="x.id"
            type="button"
            role="tab"
            class="dd__tab"
            :aria-selected="tab === x.id"
            :aria-controls="`data-panel-${x.id}`"
            :tabindex="tab === x.id ? 0 : -1"
            :data-testid="`data-tab-${x.id}`"
            @click="tab = x.id"
          >
            <component :is="x.icon" :size="16" aria-hidden="true" />{{ t(`data.tabs.${x.id}`) }}
          </button>
        </div>
        <div :id="`data-panel-${tab}`" class="dd__panel" role="tabpanel" :aria-labelledby="`data-tab-${tab}`" tabindex="-1">
          <StoragePanel v-if="tab === 'storage'" />
          <ArchivePanel v-else-if="tab === 'archives'" />
          <BackupsPanel v-else-if="tab === 'backups'" />
          <BasemapPanel v-else />
        </div>
      </div>
    </div>
  </v-dialog>
</template>

<style scoped>
.dd {
  grid-template-rows: auto minmax(0, 1fr);
  max-block-size: calc(100dvh - 48px);
  min-block-size: min(560px, calc(100dvh - 48px));
  overflow: hidden;
  padding: 18px 20px 0;
}
.dd__body {
  display: grid;
  grid-template-columns: 196px minmax(0, 1fr);
  min-block-size: 0;
  margin-inline: -20px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.dd__tabs {
  display: grid;
  align-content: start;
  gap: 2px;
  padding: 12px 10px;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-surface-variant));
}
.dd__tab {
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 36px;
  padding-inline: 12px;
  border-radius: 8px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.dd__tab:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.dd__tab[aria-selected='true'] {
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
  font-weight: 600;
}
.dd__panel {
  min-block-size: 0;
  overflow: auto;
  overscroll-behavior: contain;
  padding: 18px 22px 22px;
}
.dd__panel:focus-visible {
  outline-offset: -2px;
}
</style>
