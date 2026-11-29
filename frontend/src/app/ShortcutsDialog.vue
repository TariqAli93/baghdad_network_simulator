<script setup lang="ts">
/**
 * The keyboard shortcuts actually registered (AppShell and the screens' useShortcuts calls); the list follows them
 * (tests/unit/functional-completion.spec.ts). Keys are left-to-right runs in both languages.
 */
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
    { keys: ['['], label: 'panels' },
    { keys: [']'], label: 'panelsEnd' },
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
  <v-dialog v-model="ui.shortcutsOpen" max-width="720" :aria-label="t('shortcuts.title')">
    <div class="at-dialog keys" data-testid="shortcuts-dialog">
      <div class="at-dialog__head">
        <h2 class="at-dialog__title">{{ t('shortcuts.title') }}</h2>
        <button type="button" class="at-icon" :aria-label="t('common.close')" :title="t('common.close')" @click="ui.shortcutsOpen = false"><X :size="17" /></button>
      </div>
      <div class="keys__groups">
        <dl v-for="(group, g) in groups" :key="g" class="keys__list">
          <template v-for="s in group" :key="s.label">
            <dt class="keys__keys" dir="ltr">
              <kbd v-for="k in s.keys" :key="k" class="at-kbd">{{ k }}</kbd>
            </dt>
            <dd class="keys__what">{{ t(`shortcuts.${s.label}`) }}</dd>
          </template>
        </dl>
      </div>
      <p class="at-note keys__scope">{{ t('shortcuts.scope') }}</p>
    </div>
  </v-dialog>
</template>

<style scoped>
.keys__groups {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 32px;
}
.keys__list {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-content: start;
  align-items: center;
  gap: 8px 14px;
}
.keys__keys {
  display: flex;
  gap: 4px;
  justify-content: flex-end;
}
.keys__what {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.keys__scope {
  padding-block-start: 12px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
</style>
