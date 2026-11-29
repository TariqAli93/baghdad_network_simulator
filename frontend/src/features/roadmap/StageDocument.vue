<script setup lang="ts">
/**
 * One roadmap stage as a page to read (the Folio's page body): its items in their recorded order, in sections by
 * kind — verified evidence with the registry entries it cites, provisional results filled from saved records
 * (RoadmapResult), open questions — each item marked in the margin with its kind's glyph. A pager at the end leads
 * to the previous and next stage. Nothing here is generated as a conclusion; the texts are configs/roadmap.yaml's
 * (translated item by item, or shown as recorded in English).
 */
import { ArrowLeft, ArrowRight } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RoadmapStage } from '@/api/generated/model'
import RoadmapResult from '@/features/roadmap/RoadmapResult.vue'
import { KIND_ICON } from '@/features/roadmap/kinds'
import { kindGroups } from '@/features/roadmap/stages'
import { itemText, stageText } from '@/features/roadmap/text'
import { useIsolatedText } from '@/features/roadmap/useText'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ stage: RoadmapStage; stages: RoadmapStage[]; evidenceRun: string | null; panel: string; labelledBy: string }>()
const emit = defineEmits<{ go: [id: string] }>()
const { t, te } = useI18n()
const ui = useUiStore()
const ti = useIsolatedText()

const groups = computed(() => kindGroups(props.stage.items))
const position = computed(() => props.stages.findIndex((s) => s.id === props.stage.id))
const prev = computed(() => props.stages[position.value - 1] ?? null)
const next = computed(() => props.stages[position.value + 1] ?? null)
const text = (index: number, recorded: string) => itemText(props.stage.id, index, recorded, ui.lang)
const metricName = (m: string) => (te(`roadmap.metrics.${m}`) ? t(`roadmap.metrics.${m}`) : m)
const title = (s: RoadmapStage) => stageText(s.id, 'title', s.title, ui.lang)
</script>

<template>
  <div :id="panel" class="sd" role="tabpanel" :aria-labelledby="labelledBy" :data-stage="stage.id">
    <section v-for="(g, gi) in groups" :key="gi" class="sd__group" :aria-labelledby="`sd-g-${gi}`" :data-kind="g.kind">
      <h3 :id="`sd-g-${gi}`" class="sd__group-title">
        <component :is="KIND_ICON[g.kind]" :size="16" :stroke-width="2.2" class="sd__glyph" :class="`kind-${g.kind}`" aria-hidden="true" />
        {{ t(`roadmap.kinds.${g.kind}`) }}
      </h3>
      <p class="sd__hint">{{ ti(`roadmap.kindHints.${g.kind}`) }}</p>
      <ol class="sd__items">
        <li v-for="{ item, index } in g.items" :key="index" class="sd__item" :data-kind="item.kind" data-testid="roadmap-item">
          <span class="sd__mark" :class="`kind-${item.kind}`" aria-hidden="true"><component :is="KIND_ICON[item.kind]" :size="14" :stroke-width="2.2" /></span>
          <div class="sd__body">
            <p
              class="sd__text"
              :lang="text(index, item.text).lang"
              :dir="text(index, item.text).lang === 'en' ? 'ltr' : undefined"
              :title="ui.lang === 'ar' && text(index, item.text).lang === 'en' ? t('roadmap.recordedEnglish') : undefined"
            >
              {{ text(index, item.text).text }}
            </p>
            <p v-if="item.sources?.length" class="sd__cite">
              <span class="sd__cite-label">{{ t('roadmap.sources') }}</span>
              <bdi v-for="src in item.sources" :key="src" dir="ltr" class="sd__ref" title="docs/references.md">{{ src }}</bdi>
            </p>
            <template v-if="item.kind === 'result' && item.metric">
              <p class="sd__metric">{{ t('roadmap.metric') }}: <span class="sd__metric-name">{{ metricName(item.metric) }}</span></p>
              <RoadmapResult :metric="item.metric" :run-id="evidenceRun ?? ''" />
            </template>
          </div>
        </li>
      </ol>
    </section>

    <nav v-if="prev || next" class="sd__pager" :aria-label="t('roadmap.pager.label')">
      <button v-if="prev" type="button" class="sd__pg" data-testid="roadmap-prev" @click="emit('go', prev.id)">
        <ArrowLeft :size="16" class="sd__pg-icon sd__pg-icon--back" aria-hidden="true" />
        <span class="sd__pg-text">
          <span class="sd__pg-dir">{{ t('roadmap.pager.prev') }}</span>
          <span class="sd__pg-title" :lang="title(prev).lang">{{ title(prev).text }}</span>
        </span>
      </button>
      <button v-if="next" type="button" class="sd__pg sd__pg--next" data-testid="roadmap-next" @click="emit('go', next.id)">
        <span class="sd__pg-text">
          <span class="sd__pg-dir">{{ t('roadmap.pager.next') }}</span>
          <span class="sd__pg-title" :lang="title(next).lang">{{ title(next).text }}</span>
        </span>
        <ArrowRight :size="16" class="sd__pg-icon" aria-hidden="true" />
      </button>
    </nav>
  </div>
</template>

<style scoped>
.sd {
  display: grid;
  gap: 32px;
  padding-block-end: 8px;
}
.sd__group {
  display: grid;
  gap: 4px;
}
.sd__group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9375rem;
  line-height: 1.4;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.sd__hint {
  max-inline-size: 72ch;
  padding-inline-start: 24px;
  font-size: 0.75rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-3));
}
.sd__items {
  display: grid;
  gap: 18px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
/* the kind's glyph in the margin, at the reading start of the text */
.sd__item {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
}
.sd__mark {
  display: grid;
  place-items: start;
  padding-block-start: 4px;
}
.sd__body {
  display: grid;
  gap: 6px;
  min-inline-size: 0;
}
.sd__text {
  max-inline-size: 72ch;
  font-size: 0.875rem;
  line-height: 1.6;
  color: rgb(var(--v-theme-ink));
  text-wrap: pretty;
}
.sd__text:lang(ar) {
  line-height: 1.75;
}
.sd__cite {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.sd__cite-label {
  margin-inline-end: 2px;
}
/* a registry id: a citation mark, never a link the studio cannot open (docs/references.md is the registry) */
.sd__ref {
  display: inline-flex;
  align-items: center;
  block-size: 20px;
  padding-inline: 7px;
  border-radius: 6px;
  font-size: 0.6875rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.sd__metric {
  margin-block-start: 4px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.sd__metric-name {
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.kind-verified {
  color: rgb(var(--v-theme-success));
}
.kind-result {
  color: rgb(var(--v-theme-warning));
}
.kind-question {
  color: rgb(var(--v-theme-info));
}

.sd__pager {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px;
  padding-block-start: 20px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sd__pg {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  max-inline-size: 22rem;
  padding: 10px 14px;
  border-radius: 10px;
  text-align: start;
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
  transition: background-color 120ms ease-out, box-shadow 120ms ease-out;
}
.sd__pg:hover {
  background: rgba(var(--v-theme-ink), 0.05);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.sd__pg:active {
  scale: 0.98;
}
.sd__pg--next {
  margin-inline-start: auto;
  text-align: end;
}
.sd__pg-text {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.sd__pg-dir {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.sd__pg-title {
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
}
/* arrows point along the reading direction */
.sd__pg-icon:dir(rtl) {
  scale: -1 1;
}
@media (prefers-reduced-motion: reduce) {
  .sd__pg:active {
    scale: none;
  }
}
</style>
