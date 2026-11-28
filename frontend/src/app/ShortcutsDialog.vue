<script setup lang="ts">
import { X } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()

const groups: { keys: string[]; label: string }[][] = [
  [
    { keys: ['Ctrl', 'K'], label: 'palette' },
    { keys: ['Alt', '1–7'], label: 'screens' },
    { keys: ['Ctrl', 'Z'], label: 'undo' },
    { keys: ['Ctrl', 'Y'], label: 'redo' },
    { keys: ['Ctrl', 'S'], label: 'save' },
    { keys: ['Ctrl', 'Enter'], label: 'run' },
  ],
  [
    { keys: ['V'], label: 'select' },
    { keys: ['A'], label: 'addStation' },
    { keys: ['G'], label: 'move' },
    { keys: ['M'], label: 'measure' },
    { keys: ['Delete'], label: 'delete' },
    { keys: ['1–5'], label: 'bands' },
    { keys: ['[', ']'], label: 'panels' },
    { keys: ['B'], label: 'drawer' },
    { keys: ['P'], label: 'view3d' },
    { keys: ['Esc'], label: 'escape' },
  ],
]
</script>

<template>
  <v-dialog v-model="ui.shortcutsOpen" max-width="640">
    <v-card class="tw:border tw:border-line">
      <div class="tw:flex tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-4 tw:py-2.5">
        <h2 class="tw:text-sm tw:font-semibold">{{ t('shortcuts.title') }}</h2>
        <v-btn icon variant="text" size="small" :aria-label="t('common.close')" @click="ui.shortcutsOpen = false"><X :size="16" /></v-btn>
      </div>
      <div class="tw:grid tw:gap-x-8 tw:p-4 tw:sm:grid-cols-2">
        <dl v-for="(group, g) in groups" :key="g" class="tw:grid tw:grid-cols-[auto_1fr] tw:items-center tw:gap-x-4 tw:gap-y-2 tw:text-xs">
          <template v-for="s in group" :key="s.label">
            <dt class="tw:flex tw:gap-1" dir="ltr">
              <kbd v-for="k in s.keys" :key="k" class="mono tw:rounded tw:border tw:border-line tw:bg-surface-variant tw:px-1.5 tw:py-0.5 tw:text-2xs">{{ k }}</kbd>
            </dt>
            <dd class="tw:text-ink-2">{{ t(`shortcuts.${s.label}`) }}</dd>
          </template>
        </dl>
      </div>
    </v-card>
  </v-dialog>
</template>
