<script setup lang="ts">
/**
 * The command palette (Ctrl+K): the shown screen's commands first, then the screens and the global commands, filtered
 * as you type. A combobox over a listbox: focus stays in the field, the arrow keys move the active option
 * (aria-activedescendant), Enter runs it, Escape closes. No animation: it is opened many times a day.
 */
import { Keyboard, Languages, Search, Settings, SunMoon } from '@lucide/vue'
import { computed, nextTick, ref, watch, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { SCREENS } from '@/app/screens'
import { useCommands } from '@/composables/commands'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const router = useRouter()
const screenCommands = useCommands()

interface Item {
  id: string
  label: string
  hint?: string
  icon: Component
  run: () => void
}

const query = ref('')
const index = ref(0)
const field = ref<HTMLInputElement | null>(null)

const items = computed<Item[]>(() => [
  ...screenCommands.list.value,
  ...SCREENS.map((s) => ({
    id: `go-${s.key}`,
    label: t('palette.goTo', { screen: t(`nav.${s.key}`) }),
    hint: `Alt+${s.n}`,
    icon: s.icon,
    run: () => void router.push(s.path),
  })),
  { id: 'theme', label: t('palette.toggleTheme'), icon: SunMoon, run: () => (ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark') },
  { id: 'lang', label: t('palette.toggleLanguage'), icon: Languages, run: () => (ui.lang = ui.lang === 'ar' ? 'en' : 'ar') },
  { id: 'settings', label: t('palette.openSettings'), icon: Settings, run: () => (ui.settingsOpen = true) },
  { id: 'shortcuts', label: t('palette.showShortcuts'), hint: '?', icon: Keyboard, run: () => (ui.shortcutsOpen = true) },
])

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? items.value.filter((i) => i.label.toLowerCase().includes(q) || i.id.includes(q)) : items.value
})

watch(filtered, () => (index.value = 0))
watch(
  () => ui.paletteOpen,
  async (open) => {
    if (!open) return
    query.value = ''
    await nextTick()
    field.value?.focus()
  },
)
watch(index, async (i) => {
  await nextTick()
  document.getElementById(`palette-${filtered.value[i]?.id ?? ''}`)?.scrollIntoView({ block: 'nearest' })
})

function choose(item: Item | undefined): void {
  if (!item) return
  ui.paletteOpen = false
  item.run()
}

function onKey(e: KeyboardEvent): void {
  if (e.key === 'ArrowDown') {
    index.value = Math.min(index.value + 1, filtered.value.length - 1)
    e.preventDefault()
  } else if (e.key === 'ArrowUp') {
    index.value = Math.max(index.value - 1, 0)
    e.preventDefault()
  } else if (e.key === 'Home' && !query.value) {
    index.value = 0
    e.preventDefault()
  } else if (e.key === 'End' && !query.value) {
    index.value = filtered.value.length - 1
    e.preventDefault()
  } else if (e.key === 'Enter') {
    choose(filtered.value[index.value])
    e.preventDefault()
  }
}
</script>

<template>
  <v-dialog v-model="ui.paletteOpen" max-width="600" location="top" :transition="false" :aria-label="t('nav.commands')">
    <div class="pal">
      <div class="pal__search">
        <Search :size="17" class="pal__icon" aria-hidden="true" />
        <input
          ref="field"
          v-model="query"
          class="pal__input"
          :placeholder="t('palette.placeholder')"
          role="combobox"
          aria-expanded="true"
          aria-autocomplete="list"
          aria-controls="palette-list"
          :aria-label="t('nav.commands')"
          :aria-activedescendant="filtered[index] ? `palette-${filtered[index]!.id}` : undefined"
          @keydown="onKey"
        />
        <kbd class="at-kbd">Esc</kbd>
      </div>
      <ul id="palette-list" role="listbox" class="pal__list" :aria-label="t('nav.commands')">
        <li
          v-for="(item, i) in filtered"
          :id="`palette-${item.id}`"
          :key="item.id"
          role="option"
          :aria-selected="i === index"
          class="pal__item"
          :class="{ 'pal__item--active': i === index }"
          @mousemove="index = i"
          @click="choose(item)"
        >
          <component :is="item.icon" :size="16" class="pal__item-icon" aria-hidden="true" />
          <span class="pal__label">{{ item.label }}</span>
          <kbd v-if="item.hint" class="at-kbd">{{ item.hint }}</kbd>
        </li>
        <li v-if="!filtered.length" class="pal__none" role="option" aria-disabled="true" aria-selected="false">{{ t('palette.noMatch') }}</li>
      </ul>
      <p class="pal__keys" aria-hidden="true">{{ t('shell.palette.keys') }}</p>
    </div>
  </v-dialog>
</template>

<style scoped>
.pal {
  display: grid;
  margin-block-start: 72px;
  overflow: hidden;
  border-radius: 14px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
}
.pal__search {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-inline: 16px 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.pal__icon {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.pal__input {
  flex: 1;
  min-inline-size: 0;
  block-size: 52px;
  border: 0;
  outline: none;
  background: transparent;
  font: inherit;
  font-size: 1rem;
  color: rgb(var(--v-theme-ink));
}
.pal__input::placeholder {
  color: rgb(var(--v-theme-ink-3));
}
/* the field is the dialog's only input; the active option carries the visible focus */
.pal__input:focus-visible {
  outline: none;
}
.pal__list {
  max-block-size: min(50vh, 440px);
  padding: 6px;
  overflow: auto;
}
.pal__item {
  display: flex;
  align-items: center;
  gap: 12px;
  min-block-size: 38px;
  padding-inline: 10px;
  border-radius: 8px;
  font-size: 0.875rem;
  cursor: pointer;
}
.pal__item-icon {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.pal__label {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pal__item--active {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.pal__item--active .pal__item-icon {
  color: rgb(var(--v-theme-ink));
}
.pal__none {
  padding: 14px 12px;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink-3));
}
.pal__keys {
  padding: 8px 16px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  background: rgb(var(--v-theme-surface-variant));
}
</style>
