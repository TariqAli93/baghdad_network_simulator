<script setup lang="ts">
/**
 * The Reports index (Folio index sheet): the contents of the rendered report — its section headings in the report's
 * language, the one in view marked while the page scrolls, each a jump to it — and what every report holds: the
 * report sections as a plain list with check marks (functional audit F12: every report holds every section the run
 * has data for, so there is nothing to choose; never checkboxes).
 */
import { Check } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { ReportOutline } from '@/features/reports/outline'
import { REPORT_SECTIONS } from '@/features/reports/sections'

defineProps<{ outline: ReportOutline | null; active: number; loading: boolean }>()
const emit = defineEmits<{ go: [index: number] }>()
const { t } = useI18n()
</script>

<template>
  <div class="rc">
    <nav class="rc__block" :aria-label="t('reports.contents.title')" data-testid="report-contents">
      <h2 class="rc__eyebrow">{{ t('reports.contents.title') }}</h2>
      <p v-if="loading" class="rc__quiet" role="status">{{ t('reports.preview.loading') }}</p>
      <p v-else-if="!outline?.sections.length" class="rc__quiet">{{ t('reports.contents.none') }}</p>
      <ol v-else class="rc__toc" :lang="outline.lang">
        <li v-for="s in outline.sections" :key="s.index">
          <button
            type="button"
            class="rc__link"
            :aria-current="s.index === active ? 'location' : undefined"
            :title="s.title"
            @click="emit('go', s.index)"
          >
            <bdi :dir="s.lang === 'ar' ? 'rtl' : 'ltr'" :lang="s.lang">{{ s.title }}</bdi>
          </button>
        </li>
      </ol>
    </nav>

    <section class="rc__block rc__holds" aria-labelledby="rep-sections">
      <h2 id="rep-sections" class="rc__eyebrow">{{ t('reports.sections.title') }}</h2>
      <ul class="rc__sections" data-testid="report-sections">
        <li v-for="s in REPORT_SECTIONS" :key="s">
          <Check :size="14" :stroke-width="2.4" class="rc__check" aria-hidden="true" />
          <span>{{ t(`reports.sections.${s}`) }}</span>
        </li>
      </ul>
      <p class="rc__note">{{ t('reports.sections.note') }}</p>
    </section>
  </div>
</template>

<style scoped>
.rc {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 20px;
  padding: 16px 12px 20px;
}
.rc__block {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  min-inline-size: 0;
}
.rc__holds {
  padding-block-start: 16px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.rc__eyebrow {
  padding-inline: 8px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.rc__quiet {
  padding-inline: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
.rc__toc {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.rc__link {
  display: block;
  inline-size: 100%;
  padding: 6px 8px;
  border-radius: 8px;
  overflow: hidden;
  font-size: 0.8125rem;
  line-height: 1.4;
  text-align: start;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink-2));
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.rc__link:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.05);
}
/* the section in view: the selected row with the ink edge at the reading start */
.rc__link[aria-current='location'] {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 3px 0 0 rgb(var(--v-theme-ink));
}
.rc__link[aria-current='location']:dir(rtl) {
  box-shadow: inset -3px 0 0 rgb(var(--v-theme-ink));
}
.rc__sections {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 4px;
  margin: 0;
  padding: 0 8px;
  list-style: none;
}
.rc__sections li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 0.8125rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-2));
}
.rc__check {
  flex: none;
  margin-block-start: 2px;
  color: rgb(var(--v-theme-success));
}
.rc__note {
  padding-inline: 8px;
  font-size: 0.75rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
.rc__note:lang(ar) {
  line-height: 1.65;
}
</style>
