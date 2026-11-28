<script setup lang="ts">
import { Moon, Search, Sun } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import JobStatus from '@/app/JobStatus.vue'
import { SCREENS } from '@/app/screens'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const ui = useUiStore()

const screen = computed(() => SCREENS.find((s) => route.path.startsWith(s.path)))
</script>

<template>
  <header class="topbar tw:flex tw:min-w-0 tw:items-center tw:gap-3 tw:border-b tw:border-line tw:bg-surface tw:ps-3 tw:pe-2">
    <div class="tw:flex tw:min-w-0 tw:shrink-0 tw:items-baseline tw:gap-2">
      <h1 class="tw:truncate tw:text-[14px] tw:font-semibold tw:text-ink">{{ screen ? t(`nav.${screen.key}`) : t('app.name') }}</h1>
      <span class="tw:hidden tw:truncate tw:text-xs tw:text-ink-3 tw:2xl:inline">{{ t('app.name') }}</span>
    </div>
    <!-- each screen teleports its own context toolbar here -->
    <div id="screen-toolbar" class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2" />
    <JobStatus />
    <button type="button" class="topbar__search tw:hidden tw:items-center tw:gap-2 tw:rounded-control tw:border tw:border-line tw:px-2 tw:py-1 tw:text-xs tw:text-ink-3 tw:lg:flex" @click="ui.paletteOpen = true">
      <Search :size="14" />
      <span class="tw:hidden tw:2xl:inline">{{ t('palette.placeholder') }}</span>
      <kbd class="mono tw:rounded tw:border tw:border-line tw:px-1 tw:text-2xs">Ctrl K</kbd>
    </button>
    <v-btn-toggle v-model="ui.lang" mandatory density="compact" :aria-label="t('settings.language')">
      <v-btn value="ar" size="x-small" lang="ar" min-width="30" height="26">ع</v-btn>
      <v-btn value="en" size="x-small" lang="en" min-width="30" height="26">EN</v-btn>
    </v-btn-toggle>
    <v-btn
      icon
      size="small"
      variant="text"
      :aria-label="t('palette.toggleTheme')"
      @click="ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark'"
    >
      <Sun v-if="ui.theme === 'dark'" :size="17" />
      <Moon v-else :size="17" />
    </v-btn>
  </header>
</template>

<style scoped>
.topbar__search:hover {
  border-color: rgb(var(--v-theme-border-strong));
  color: rgb(var(--v-theme-ink-2));
}
</style>
