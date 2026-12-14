<script setup lang="ts">
/**
 * The screen index (Atlas): the seven screens in workflow order at the reading start (an ordered list), each an icon
 * with its step number and short name under it (no guessing from icons alone), the current one as an ink pill. Its
 * accessible name is the step number and the full screen name (which contains the short one); the tooltip adds the
 * shortcut (Alt+1–7, the step number). The mark above the list is not a link (Projects is step 1). At the foot: the keyboard
 * shortcuts and the settings. The Studio's stage rail is the Studio's own; this is the application's navigation.
 */
import { Keyboard, Settings } from '@lucide/vue'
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
  <nav class="rail" :aria-label="t('shell.nav.label')">
    <!-- the application's mark only (Projects is the first entry of the list): not a second link, no extra tab stop -->
    <span class="rail__mark" role="img" :aria-label="t('app.name')" :title="t('app.name')">
      <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
        <circle cx="10" cy="10" r="3" fill="currentColor" />
        <path d="M10 10 L17 6 A8 8 0 0 1 17 14 Z" fill="currentColor" opacity=".4" />
        <circle cx="10" cy="10" r="8.25" fill="none" stroke="currentColor" stroke-width="1.5" />
      </svg>
    </span>
    <ol class="rail__list">
      <li v-for="s in SCREENS" :key="s.key">
        <v-tooltip :text="`${t(`nav.${s.key}`)}  ·  Alt+${s.n}`" location="end" :open-delay="500">
          <template #activator="{ props }">
            <RouterLink
              v-bind="props"
              :to="s.path"
              class="rail__item"
              :class="{ 'rail__item--active': active(s.path) }"
              :aria-label="`${s.n} ${t(`nav.${s.key}`)}`"
              :aria-current="active(s.path) ? 'page' : undefined"
              :data-screen="s.key"
            >
              <span class="rail__pill"><component :is="s.icon" :size="19" :stroke-width="1.8" aria-hidden="true" /></span>
              <span class="rail__label" aria-hidden="true"><span class="rail__num">{{ s.n }}</span> {{ t(`shell.nav.short.${s.key}`) }}</span>
            </RouterLink>
          </template>
        </v-tooltip>
      </li>
    </ol>
    <div class="rail__foot">
      <v-tooltip :text="`${t('shell.top.shortcuts')}  ·  ?`" location="end">
        <template #activator="{ props }">
          <button v-bind="props" type="button" class="rail__tool" :aria-label="t('shell.top.shortcuts')" data-testid="open-shortcuts" @click="ui.shortcutsOpen = true">
            <Keyboard :size="18" :stroke-width="1.8" />
          </button>
        </template>
      </v-tooltip>
      <v-tooltip :text="t('nav.settings')" location="end">
        <template #activator="{ props }">
          <button v-bind="props" type="button" class="rail__tool" :aria-label="t('nav.settings')" data-testid="open-settings" @click="ui.settingsOpen = true">
            <Settings :size="18" :stroke-width="1.8" />
          </button>
        </template>
      </v-tooltip>
    </div>
  </nav>
</template>

<style scoped>
.rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  min-block-size: 0;
  padding-block: 8px 10px;
  overflow-y: auto;
  scrollbar-width: none;
}
.rail__mark {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 36px;
  block-size: 36px;
  margin-block-end: 10px;
  border-radius: 10px;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.rail__list {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.rail__item {
  display: grid;
  justify-items: center;
  gap: 3px;
  /* the link's box keeps 6 px of the rail free at the window's edge; a long label may overhang it */
  inline-size: 64px;
  padding-block: 5px 6px;
  border-radius: 10px;
  color: rgb(var(--v-theme-ink-2));
  text-decoration: none;
}
.rail__pill {
  display: grid;
  place-items: center;
  inline-size: 44px;
  block-size: 28px;
  border-radius: 999px;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.rail__label {
  max-inline-size: 72px;
  overflow: hidden;
  font-size: 0.75rem;
  line-height: 1.25;
  font-weight: 500;
  text-align: center;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rail__num {
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-3));
}
.rail__item--active .rail__num {
  color: rgb(var(--v-theme-ink-2));
}
.rail__item:hover .rail__pill {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.07);
}
.rail__item:hover .rail__label {
  color: rgb(var(--v-theme-ink));
}
.rail__item--active .rail__pill,
.rail__item--active:hover .rail__pill {
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.rail__item--active .rail__label {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
}
.rail__item:focus-visible {
  outline-offset: 0;
}
.rail__foot {
  display: grid;
  gap: 4px;
  margin-block-start: auto;
  padding-block-start: 8px;
}
.rail__tool {
  display: grid;
  place-items: center;
  inline-size: 40px;
  block-size: 40px;
  border-radius: 10px;
  color: rgb(var(--v-theme-ink-2));
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.rail__tool:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.07);
}
</style>
