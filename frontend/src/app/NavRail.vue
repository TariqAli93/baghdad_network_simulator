<script setup lang="ts">
import { Command, Settings } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import { SCREENS } from '@/app/screens'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const ui = useUiStore()

function active(path: string): boolean {
  return route.path === path || route.path.startsWith(`${path}/`)
}
</script>

<template>
  <nav class="rail tw:flex tw:flex-col tw:items-center tw:gap-1 tw:border-e tw:border-line tw:bg-surface tw:py-2" :aria-label="t('app.studio')">
    <RouterLink to="/projects" class="rail__mark tw:mb-2 tw:grid tw:size-9 tw:place-items-center tw:rounded-panel" :aria-label="t('app.name')">
      <img src="/favicon.svg" alt="" width="26" height="26" />
    </RouterLink>
    <v-tooltip v-for="s in SCREENS" :key="s.key" :text="`${t(`nav.${s.key}`)}  ·  Alt+${s.n}`" location="end">
      <template #activator="{ props }">
        <RouterLink
          v-bind="props"
          :to="s.path"
          class="rail__item tw:relative tw:grid tw:size-10 tw:place-items-center tw:rounded-control"
          :class="{ 'rail__item--active': active(s.path) }"
          :aria-label="t(`nav.${s.key}`)"
          :aria-current="active(s.path) ? 'page' : undefined"
        >
          <component :is="s.icon" :size="19" :stroke-width="1.7" />
        </RouterLink>
      </template>
    </v-tooltip>
    <div class="tw:flex-1" />
    <v-tooltip :text="`${t('nav.commands')}  ·  Ctrl+K`" location="end">
      <template #activator="{ props }">
        <button v-bind="props" type="button" class="rail__item tw:grid tw:size-10 tw:place-items-center tw:rounded-control" :aria-label="t('nav.commands')" @click="ui.paletteOpen = true">
          <Command :size="18" :stroke-width="1.7" />
        </button>
      </template>
    </v-tooltip>
    <v-tooltip :text="t('nav.settings')" location="end">
      <template #activator="{ props }">
        <button v-bind="props" type="button" class="rail__item tw:grid tw:size-10 tw:place-items-center tw:rounded-control" :aria-label="t('nav.settings')" @click="ui.settingsOpen = true">
          <Settings :size="18" :stroke-width="1.7" />
        </button>
      </template>
    </v-tooltip>
  </nav>
</template>

<style scoped>
.rail__item {
  color: rgb(var(--v-theme-ink-2));
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.rail__item:hover {
  background: rgb(var(--v-theme-surface-variant));
  color: rgb(var(--v-theme-ink));
}
.rail__item--active,
.rail__item--active:hover {
  background: rgb(var(--v-theme-primary) / 0.13);
  color: rgb(var(--v-theme-primary));
}
</style>
