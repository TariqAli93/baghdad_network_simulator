<script setup lang="ts">
/** The keyboard shortcuts actually registered (AppShell and the screens' useShortcuts calls); the list follows them. */
import { X } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()

const groups: { keys: string[]; label: string }[][] = [
  [
    { keys: ['Ctrl', 'K'], label: 'palette' },
    { keys: ['Alt', '1–7'], label: 'screens' },
    { keys: ['Shift', '?'], label: 'help' },
    { keys: ['Ctrl', 'Z'], label: 'undo' },
    { keys: ['Ctrl', 'Y'], label: 'redo' },
    { keys: ['Ctrl', 'S'], label: 'save' },
    { keys: ['Ctrl', 'Enter'], label: 'run' },
    { keys: ['[', ']'], label: 'panels' },
    { keys: ['B'], label: 'drawer' },
  ],
  [
    { keys: ['V'], label: 'select' },
    { keys: ['A'], label: 'addStation' },
    { keys: ['G'], label: 'move' },
    { keys: ['M'], label: 'measure' },
    { keys: ['Shift', 'A'], label: 'addCentre' },
    { keys: ['I'], label: 'inspectCentre' },
    { keys: ['Delete'], label: 'delete' },
    { keys: ['1–5'], label: 'bands' },
    { keys: ['F'], label: 'fit' },
    { keys: ['C'], label: 'candidates' },
    { keys: ['P'], label: 'view3d' },
    { keys: ['Esc'], label: 'escape' },
  ],
]
</script>

<template>
  <v-dialog v-model="ui.shortcutsOpen" max-width="680">
    <v-card class="tw:border tw:border-line" data-testid="shortcuts-dialog">
      <div class="tw:flex tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-4 tw:py-2.5">
        <h2 class="tw:text-sm tw:font-semibold">{{ t('shortcuts.title') }}</h2>
        <v-btn icon variant="text" size="small" :aria-label="t('common.close')" @click="ui.shortcutsOpen = false"><X :size="16" /></v-btn>
      </div>
      <div class="tw:grid tw:gap-x-8 tw:p-4 tw:sm:grid-cols-2">
        <dl v-for="(group, g) in groups" :key="g" class="tw:grid tw:grid-cols-[auto_1fr] tw:content-start tw:items-center tw:gap-x-4 tw:gap-y-2 tw:text-xs">
          <template v-for="s in group" :key="s.label">
            <dt class="tw:flex tw:gap-1" dir="ltr">
              <kbd v-for="k in s.keys" :key="k" class="mono tw:rounded tw:border tw:border-line tw:bg-surface-variant tw:px-1.5 tw:py-0.5 tw:text-2xs">{{ k }}</kbd>
            </dt>
            <dd class="tw:text-ink-2">{{ t(`shortcuts.${s.label}`) }}</dd>
          </template>
        </dl>
      </div>
      <p class="tw:border-t tw:border-line tw:px-4 tw:py-2.5 tw:text-2xs tw:text-ink-3">{{ t('shortcuts.scope') }}</p>
    </v-card>
  </v-dialog>
</template>
