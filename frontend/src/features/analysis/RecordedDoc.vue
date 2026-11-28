<script setup lang="ts">
/**
 * A recorded Markdown note as the backend parsed it (headings, paragraphs, lists, tables; historical approval labels
 * already replaced by the result class by bns.analysis.classification.display_text). Recorded notes are English
 * documents: they are shown left to right, never translated.
 */
import { useI18n } from 'vue-i18n'

import { useUiStore } from '@/stores/ui'

defineProps<{ blocks: Record<string, unknown>[]; source?: string }>()
const { t } = useI18n()
const ui = useUiStore()

/** **bold** spans of a recorded line */
function parts(text: unknown): { text: string; bold: boolean }[] {
  return String(text ?? '')
    .split(/(\*\*[^*]+\*\*)/)
    .filter(Boolean)
    .map((s) => (s.startsWith('**') && s.endsWith('**') ? { text: s.slice(2, -2), bold: true } : { text: s.replace(/`/g, ''), bold: false }))
}
const rows = (b: Record<string, unknown>) => (b.rows ?? []) as string[][]
const header = (b: Record<string, unknown>) => (b.header ?? []) as string[]
const items = (b: Record<string, unknown>) => (b.items ?? []) as string[]
</script>

<template>
  <div class="rdoc tw:grid tw:gap-1.5 tw:text-xs" dir="ltr" lang="en">
    <p v-if="ui.lang !== 'en'" class="tw:text-2xs tw:text-ink-3" dir="auto" :lang="ui.lang">{{ t('analysis.recorded.english') }}</p>
    <p v-if="source" class="tw:text-2xs tw:text-ink-3"><bdi class="mono">{{ source }}</bdi></p>
    <template v-for="(b, i) in blocks" :key="i">
      <component :is="Number(b.level) <= 2 ? 'h4' : 'h5'" v-if="b.kind === 'heading'" class="tw:font-semibold tw:text-ink" :class="Number(b.level) === 1 ? 'tw:text-ink-2' : ''">
        <template v-for="(s, k) in parts(b.text)" :key="k"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
      </component>
      <p v-else-if="b.kind === 'paragraph'" class="tw:text-ink-2">
        <template v-for="(s, k) in parts(b.text)" :key="k"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
      </p>
      <ul v-else-if="b.kind === 'list'" class="tw:list-disc tw:ps-5 tw:text-ink-2">
        <li v-for="(it, k) in items(b)" :key="k">
          <template v-for="(s, m) in parts(it)" :key="m"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
        </li>
      </ul>
      <div v-else-if="b.kind === 'table'" class="tw:overflow-x-auto">
        <table class="rdoc__table">
          <thead>
            <tr><th v-for="(h, k) in header(b)" :key="k">{{ h }}</th></tr>
          </thead>
          <tbody>
            <tr v-for="(r, k) in rows(b)" :key="k">
              <td v-for="(c, m) in r" :key="m">
                <template v-for="(s, n) in parts(c)" :key="n"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>

<style scoped>
.rdoc__table {
  border-collapse: collapse;
  font-size: 0.6875rem;
}
.rdoc__table th,
.rdoc__table td {
  border: 1px solid rgb(var(--v-theme-border));
  padding: 2px 6px;
  text-align: start;
  white-space: nowrap;
}
.rdoc__table th {
  background: rgb(var(--v-theme-surface-variant));
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
</style>
