<script setup lang="ts">
/**
 * Settings (Atlas dialog, level 2): the interface language and theme (segmented controls), the engine this computer
 * runs (versions from GET /health), the studio's storage (GET /data/storage) and the data manager.
 */
import { HardDrive, X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetStorage } from '@/api/generated/storage/storage'
import { useGetHealth } from '@/api/generated/system/system'
import Qty from '@/components/Qty.vue'
import Segmented from '@/components/Segmented.vue'
import DataDialog from '@/features/data/DataDialog.vue'
import type { Lang } from '@/i18n'
import { useUiStore, type ThemePreference } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const health = useGetHealth({ query: { enabled: computed(() => ui.settingsOpen) } })
const storage = useGetStorage({ query: { enabled: computed(() => ui.settingsOpen) } })
const dataOpen = ref(false)

const cacheEntries = computed(() => (storage.data.value?.inventory as { pathgain_cache?: { entries?: number } } | undefined)?.pathgain_cache?.entries ?? '—')
const engineRows = computed(() => Object.entries(health.data.value?.engine ?? {}))
const languages = [
  { value: 'ar' as Lang, label: 'العربية' },
  { value: 'en' as Lang, label: 'English' },
]
const themes = computed(() => [
  { value: 'light' as ThemePreference, label: t('settings.themeLight') },
  { value: 'dark' as ThemePreference, label: t('settings.themeDark') },
  { value: 'system' as ThemePreference, label: t('settings.themeSystem') },
])

function mb(bytes: number | null | undefined): string {
  return bytes == null ? '—' : (bytes / 1e6).toFixed(1)
}
</script>

<template>
  <v-dialog v-model="ui.settingsOpen" max-width="640" :aria-label="t('settings.title')">
    <div class="at-dialog set">
      <div class="at-dialog__head">
        <h2 class="at-dialog__title">{{ t('settings.title') }}</h2>
        <button type="button" class="at-icon" :aria-label="t('common.close')" :title="t('common.close')" @click="ui.settingsOpen = false"><X :size="17" /></button>
      </div>
      <div class="set__body">
        <section class="set__prefs">
          <span class="set__label">{{ t('settings.language') }}</span>
          <Segmented v-model="ui.lang" :options="languages" :label="t('settings.language')" />
          <span class="set__label">{{ t('settings.theme') }}</span>
          <Segmented v-model="ui.themePreference" :options="themes" :label="t('settings.theme')" />
        </section>

        <section class="set__sec">
          <h3 class="at-sec__title">{{ t('settings.engine') }}</h3>
          <dl class="at-rows">
            <div v-for="[k, v] in engineRows" :key="k">
              <dt><bdi dir="ltr" class="mono">{{ k }}</bdi></dt>
              <dd><bdi dir="ltr" class="num">{{ v }}</bdi></dd>
            </div>
            <div v-if="health.data.value">
              <dt>GPU</dt>
              <dd><bdi dir="ltr">{{ health.data.value.gpu ?? t('common.none') }}</bdi></dd>
            </div>
          </dl>
        </section>

        <section v-if="storage.data.value" class="set__sec">
          <div class="set__row">
            <h3 class="at-sec__title">{{ t('settings.storage') }}</h3>
            <v-btn variant="outlined" :prepend-icon="HardDrive" data-testid="open-data" @click="dataOpen = true">{{ t('data.open') }}</v-btn>
          </div>
          <dl class="at-rows">
            <div v-for="f in storage.data.value.folders" :key="f.path">
              <dt><bdi dir="ltr" class="mono">{{ f.path }}</bdi></dt>
              <dd><Qty :value="mb(f.bytes)" unit="MB" /></dd>
            </div>
            <div>
              <dt>{{ t('settings.cache') }}</dt>
              <dd class="num">{{ t('settings.entries', { n: cacheEntries }) }}</dd>
            </div>
          </dl>
        </section>
      </div>
    </div>
  </v-dialog>
  <DataDialog v-model="dataOpen" />
</template>

<style scoped>
.set {
  grid-template-rows: auto minmax(0, 1fr);
  max-block-size: calc(100dvh - 48px);
  padding: 0;
  gap: 0;
  overflow: hidden;
}
.set .at-dialog__head {
  padding: 16px 16px 12px 22px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
[dir='rtl'] .set .at-dialog__head {
  padding: 16px 22px 12px 16px;
}
.set__body {
  display: grid;
  gap: 0;
  min-block-size: 0;
  overflow: auto;
}
.set__prefs {
  display: grid;
  grid-template-columns: 9rem auto;
  align-items: center;
  justify-content: start;
  gap: 12px 16px;
  padding: 18px 22px;
}
.set__label {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.set__sec {
  display: grid;
  gap: 10px;
  padding: 16px 22px 18px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.set__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
