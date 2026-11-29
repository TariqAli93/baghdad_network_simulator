<script setup lang="ts">
/**
 * The command palette (Ctrl+K), central to Direction A's keyboard-first work: every command of the studio (tools,
 * carriers, panes, save, simulate, the view) with its shortcut, filtered as you type, Arrow keys and Enter. The
 * commands come from the page (provideCommands, the production registry), plus language, theme and the design-system
 * page. Not animated: it is used dozens of times a session.
 */
import { BookOpen, Languages, Search, SunMoon } from '@lucide/vue'
import { computed, nextTick, ref, watch, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useCommands } from '@/composables/commands'
import { useUiStore } from '@/stores/ui'

import { useInstrument } from '../context'

interface Item {
  id: string
  label: string
  hint?: string
  icon: Component
  run: () => void
}

const { t } = useI18n()
const ui = useUiStore()
const ia = useInstrument()
const router = useRouter()
const screen = useCommands()
const query = ref('')
const index = ref(0)
const field = ref<HTMLInputElement | null>(null)

const items = computed<Item[]>(() => [
  ...screen.list.value,
  { id: 'lang', label: t('palette.toggleLanguage'), icon: Languages, run: () => (ui.lang = ui.lang === 'ar' ? 'en' : 'ar') },
  { id: 'theme', label: t('palette.toggleTheme'), icon: SunMoon, run: () => (ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark') },
  { id: 'system', label: t('protoA.palette.system'), icon: BookOpen, run: () => void router.push('/prototype/a/system') },
])
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? items.value.filter((i) => i.label.toLowerCase().includes(q) || i.id.includes(q) || (i.hint ?? '').toLowerCase() === q) : items.value
})
watch(filtered, () => (index.value = 0))
watch(
  () => ia.paletteOpen.value,
  async (open) => {
    if (!open) return
    query.value = ''
    await nextTick()
    field.value?.focus()
  },
)
function choose(item: Item | undefined): void {
  if (!item) return
  ia.paletteOpen.value = false
  item.run()
}
function onKey(e: KeyboardEvent): void {
  if (e.key === 'ArrowDown') index.value = Math.min(index.value + 1, filtered.value.length - 1)
  else if (e.key === 'ArrowUp') index.value = Math.max(index.value - 1, 0)
  else if (e.key === 'Enter') choose(filtered.value[index.value])
  else return
  e.preventDefault()
}
</script>

<template>
  <v-dialog v-model="ia.paletteOpen.value" max-width="600" location="top" :transition="false" :aria-label="t('protoA.palette.title')">
    <div class="ia pal" data-testid="palette">
      <div class="pal__bar">
        <Search :size="15" class="pal__icon" aria-hidden="true" />
        <input
          ref="field"
          v-model="query"
          class="pal__input"
          :placeholder="t('palette.placeholder')"
          role="combobox"
          aria-expanded="true"
          aria-controls="pa-palette-list"
          :aria-activedescendant="filtered[index] ? `pa-palette-${filtered[index]!.id}` : undefined"
          @keydown="onKey"
        />
        <kbd>Esc</kbd>
      </div>
      <ul id="pa-palette-list" role="listbox" class="pal__list">
        <li
          v-for="(item, i) in filtered"
          :id="`pa-palette-${item.id}`"
          :key="item.id"
          role="option"
          :aria-selected="i === index"
          class="pal__item"
          @mousemove="index = i"
          @click="choose(item)"
        >
          <component :is="item.icon" :size="14" class="pal__icon" />
          <span class="pal__label">{{ item.label }}</span>
          <kbd v-if="item.hint">{{ item.hint }}</kbd>
        </li>
        <li v-if="!filtered.length" class="pal__empty">{{ t('palette.noMatch') }}</li>
      </ul>
    </div>
  </v-dialog>
</template>

<style scoped>
.pal {
  margin-block-start: 72px;
  border: 1px solid rgb(var(--v-theme-border-strong));
  border-radius: 3px;
  background: rgb(var(--v-theme-surface-bright));
}
.pal__bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-inline: 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.pal__input {
  flex: 1;
  block-size: 40px;
  background: transparent;
  border: 0;
  outline: none;
  color: rgb(var(--v-theme-ink));
  font-size: var(--ia-fs-title);
}
.pal__input:focus-visible {
  outline: none;
}
.pal__icon {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.pal__list {
  max-block-size: 52vh;
  overflow: auto;
  padding: 4px;
}
.pal__item {
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 30px;
  padding-inline: 10px;
  border-radius: 2px;
  cursor: pointer;
}
.pal__item[aria-selected='true'] {
  background: color-mix(in srgb, rgb(var(--v-theme-primary)) 12%, transparent);
  box-shadow: inset 2px 0 0 rgb(var(--v-theme-primary));
}
.pal__item[aria-selected='true']:dir(rtl) {
  box-shadow: inset -2px 0 0 rgb(var(--v-theme-primary));
}
.pal__label {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pal__empty {
  padding: 14px 10px;
  color: rgb(var(--v-theme-ink-3));
}
</style>
