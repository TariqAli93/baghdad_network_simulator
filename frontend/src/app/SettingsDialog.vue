<script setup lang="ts">
import { X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetStorage } from '@/api/generated/storage/storage'
import { useGetHealth } from '@/api/generated/system/system'
import Qty from '@/components/Qty.vue'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const health = useGetHealth({ query: { enabled: computed(() => ui.settingsOpen) } })
const storage = useGetStorage({ query: { enabled: computed(() => ui.settingsOpen) } })

const cacheEntries = computed(() => (storage.data.value?.inventory as { pathgain_cache?: { entries?: number } } | undefined)?.pathgain_cache?.entries ?? '—')
const engineRows = computed(() => Object.entries(health.data.value?.engine ?? {}))

function mb(bytes: number | null | undefined): string {
  return bytes == null ? '—' : (bytes / 1e6).toFixed(1)
}
</script>

<template>
  <v-dialog v-model="ui.settingsOpen" max-width="620" scrollable>
    <v-card class="tw:border tw:border-line">
      <div class="tw:flex tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-4 tw:py-2.5">
        <h2 class="tw:text-sm tw:font-semibold">{{ t('settings.title') }}</h2>
        <v-btn icon variant="text" size="small" :aria-label="t('common.close')" @click="ui.settingsOpen = false"><X :size="16" /></v-btn>
      </div>
      <v-card-text class="tw:grid tw:gap-5 tw:p-4">
        <section class="tw:grid tw:grid-cols-[10rem_1fr] tw:items-center tw:gap-x-4 tw:gap-y-3">
          <label class="tw:text-xs tw:text-ink-2" for="set-lang">{{ t('settings.language') }}</label>
          <v-btn-toggle id="set-lang" v-model="ui.lang" mandatory>
            <v-btn value="ar" lang="ar">العربية</v-btn>
            <v-btn value="en" lang="en">English</v-btn>
          </v-btn-toggle>
          <label class="tw:text-xs tw:text-ink-2" for="set-theme">{{ t('settings.theme') }}</label>
          <v-btn-toggle id="set-theme" v-model="ui.themePreference" mandatory>
            <v-btn value="light">{{ t('settings.themeLight') }}</v-btn>
            <v-btn value="dark">{{ t('settings.themeDark') }}</v-btn>
            <v-btn value="system">{{ t('settings.themeSystem') }}</v-btn>
          </v-btn-toggle>
        </section>

        <section>
          <h3 class="tw:mb-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('settings.engine') }}</h3>
          <table class="kv tw:w-full tw:text-xs">
            <tbody>
              <tr v-for="[k, v] in engineRows" :key="k">
                <th class="tw:py-1 tw:pe-4 tw:text-start tw:font-normal tw:text-ink-3"><bdi dir="ltr" class="mono">{{ k }}</bdi></th>
                <td class="tw:py-1"><bdi dir="ltr" class="num">{{ v }}</bdi></td>
              </tr>
              <tr v-if="health.data.value">
                <th class="tw:py-1 tw:pe-4 tw:text-start tw:font-normal tw:text-ink-3">GPU</th>
                <td class="tw:py-1"><bdi dir="ltr">{{ health.data.value.gpu ?? t('common.none') }}</bdi></td>
              </tr>
            </tbody>
          </table>
        </section>

        <section v-if="storage.data.value">
          <h3 class="tw:mb-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('settings.storage') }}</h3>
          <table class="kv tw:w-full tw:text-xs">
            <tbody>
              <tr v-for="f in storage.data.value.folders" :key="f.path">
                <th class="tw:py-1 tw:pe-4 tw:text-start tw:font-normal tw:text-ink-3"><bdi dir="ltr" class="mono">{{ f.path }}</bdi></th>
                <td class="tw:py-1"><Qty :value="mb(f.bytes)" unit="MB" /></td>
              </tr>
              <tr>
                <th class="tw:py-1 tw:pe-4 tw:text-start tw:font-normal tw:text-ink-3">{{ t('settings.cache') }}</th>
                <td class="tw:py-1 num">{{ t('settings.entries', { n: cacheEntries }) }}</td>
              </tr>
            </tbody>
          </table>
        </section>
      </v-card-text>
    </v-card>
  </v-dialog>
</template>

<style scoped>
.kv tr + tr th,
.kv tr + tr td {
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
</style>
