<script setup lang="ts">
/**
 * A recorded Markdown note as the backend parsed it (headings, paragraphs, lists, tables; historical approval labels
 * already replaced by the result class by bns.analysis.classification.display_text). Recorded notes are English
 * documents: they are shown left to right, never translated; tables take the one table style.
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
  <div class="rd">
    <p v-if="ui.lang !== 'en'" class="at-note rd__lang" :lang="ui.lang">{{ t('analysis.recorded.english') }}</p>
    <div class="rd__doc" dir="ltr" lang="en">
      <p v-if="source" class="rd__source">{{ source }}</p>
      <template v-for="(b, i) in blocks" :key="i">
        <component :is="Number(b.level) <= 2 ? 'h4' : 'h5'" v-if="b.kind === 'heading'" class="rd__h" :class="{ 'rd__h--top': Number(b.level) === 1 }">
          <template v-for="(s, k) in parts(b.text)" :key="k"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
        </component>
        <p v-else-if="b.kind === 'paragraph'" class="rd__p">
          <template v-for="(s, k) in parts(b.text)" :key="k"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
        </p>
        <ul v-else-if="b.kind === 'list'" class="rd__list">
          <li v-for="(it, k) in items(b)" :key="k">
            <template v-for="(s, m) in parts(it)" :key="m"><strong v-if="s.bold">{{ s.text }}</strong><span v-else>{{ s.text }}</span></template>
          </li>
        </ul>
        <div v-else-if="b.kind === 'table'" class="rd__scroll">
          <table class="at-table at-table--compact rd__table">
            <thead>
              <tr><th v-for="(h, k) in header(b)" :key="k" scope="col">{{ h }}</th></tr>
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
  </div>
</template>

<style scoped>
.rd {
  display: grid;
  gap: 8px;
  min-inline-size: 0;
}
.rd__doc {
  display: grid;
  gap: 8px;
  min-inline-size: 0;
  font-size: 0.8125rem;
  line-height: 1.5;
  text-align: start;
}
.rd__source {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
.rd__h {
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.rd__h--top {
  font-size: 0.875rem;
}
.rd__p {
  max-inline-size: 90ch;
  color: rgb(var(--v-theme-ink-2));
}
.rd__list {
  display: grid;
  gap: 2px;
  max-inline-size: 90ch;
  padding-inline-start: 20px;
  list-style: disc;
  color: rgb(var(--v-theme-ink-2));
}
.rd__scroll {
  overflow-x: auto;
}
.rd__table {
  inline-size: auto;
  min-inline-size: 60%;
}
.rd__table th,
.rd__table td {
  white-space: nowrap;
}
</style>
