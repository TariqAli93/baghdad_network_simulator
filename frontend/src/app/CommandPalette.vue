<script setup lang="ts">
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
  } else if (e.key === 'Enter') {
    choose(filtered.value[index.value])
    e.preventDefault()
  }
}
</script>

<template>
  <v-dialog v-model="ui.paletteOpen" max-width="560" location="top" class="palette" :aria-label="t('nav.commands')">
    <v-card class="tw:mt-16 tw:border tw:border-line">
      <div class="tw:flex tw:items-center tw:gap-2 tw:border-b tw:border-line tw:px-3">
        <Search :size="16" class="tw:text-ink-3" />
        <input
          ref="field"
          v-model="query"
          class="palette__input tw:h-11 tw:flex-1 tw:bg-transparent tw:text-sm tw:text-ink"
          :placeholder="t('palette.placeholder')"
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          :aria-activedescendant="filtered[index] ? `palette-${filtered[index]!.id}` : undefined"
          @keydown="onKey"
        />
        <kbd class="mono tw:rounded tw:border tw:border-line tw:px-1 tw:text-2xs tw:text-ink-3">Esc</kbd>
      </div>
      <ul id="palette-list" role="listbox" class="tw:max-h-[50vh] tw:overflow-auto tw:p-1">
        <li
          v-for="(item, i) in filtered"
          :id="`palette-${item.id}`"
          :key="item.id"
          role="option"
          :aria-selected="i === index"
          class="palette__item tw:flex tw:cursor-pointer tw:items-center tw:gap-3 tw:rounded-control tw:px-2.5 tw:py-2 tw:text-sm"
          :class="{ 'palette__item--active': i === index }"
          @mousemove="index = i"
          @click="choose(item)"
        >
          <component :is="item.icon" :size="16" class="tw:shrink-0 tw:text-ink-3" />
          <span class="tw:flex-1 tw:truncate">{{ item.label }}</span>
          <kbd v-if="item.hint" class="mono tw:text-2xs tw:text-ink-3">{{ item.hint }}</kbd>
        </li>
        <li v-if="!filtered.length" class="tw:px-3 tw:py-4 tw:text-sm tw:text-ink-3">{{ t('palette.noMatch') }}</li>
      </ul>
    </v-card>
  </v-dialog>
</template>

<style scoped>
.palette__input {
  outline: none;
}
.palette__input:focus-visible {
  outline: none;
}
.palette__item--active {
  background: rgb(var(--v-theme-primary) / 0.1);
  color: rgb(var(--v-theme-ink));
}
</style>
