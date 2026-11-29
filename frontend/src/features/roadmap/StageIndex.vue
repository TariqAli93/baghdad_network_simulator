<script setup lang="ts">
/**
 * The roadmap's index (Folio index sheet): the four stages of configs/roadmap.yaml as a vertical timeline in their
 * recorded order, each with how many verified items, provisional results and open questions it holds; a tablist
 * whose panel is the page. Below it, what qualifies every stage: the backend's note (no date is a deployment date)
 * and the candidate 6G bands as research assumptions of the WRC-27 studies.
 */
import { nextTick, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RoadmapStage } from '@/api/generated/model'
import { KIND_ICON } from '@/features/roadmap/kinds'
import { KINDS, kindCount, stepTarget } from '@/features/roadmap/stages'
import { stageText, type Localized } from '@/features/roadmap/text'
import { useIsolatedText } from '@/features/roadmap/useText'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ stages: RoadmapStage[]; panel: string; recorded: Localized | null }>()
const selected = defineModel<string | null>({ required: true })
const { t } = useI18n()
const ui = useUiStore()
const ti = useIsolatedText()

const tabs = ref<HTMLButtonElement[]>([])
const tabId = (id: string) => `rm-tab-${id}`

function onKey(e: KeyboardEvent, i: number): void {
  const rtl = getComputedStyle(e.currentTarget as Element).direction === 'rtl'
  const next = stepTarget(e.key, i, props.stages.length, rtl)
  if (next === null) return
  e.preventDefault()
  selected.value = props.stages[next]!.id
  void nextTick(() => tabs.value[next]?.focus())
}
</script>

<template>
  <div class="si">
    <p id="rm-stages-label" class="si__eyebrow">{{ t('roadmap.stepper') }}</p>
    <ol class="si__list" role="tablist" aria-orientation="vertical" aria-labelledby="rm-stages-label" data-testid="roadmap-stages">
      <li v-for="(s, i) in stages" :key="s.id" class="si__step" role="presentation">
        <button
          :id="tabId(s.id)"
          ref="tabs"
          type="button"
          role="tab"
          class="si__tab"
          :aria-selected="s.id === selected"
          :aria-controls="panel"
          :tabindex="s.id === selected ? 0 : -1"
          :data-stage="s.id"
          @click="selected = s.id"
          @keydown="onKey($event, i)"
        >
          <span class="si__n" aria-hidden="true">{{ i + 1 }}</span>
          <span class="si__body">
            <span class="si__stage">{{ t('roadmap.stageN', { n: i + 1 }) }}</span>
            <span class="si__title" :lang="stageText(s.id, 'title', s.title, ui.lang).lang">{{ stageText(s.id, 'title', s.title, ui.lang).text }}</span>
            <span class="si__counts">
              <span v-for="k in KINDS" :key="k" class="si__count" :class="`kind-${k}`" :title="t(`roadmap.kinds.${k}`)">
                <component :is="KIND_ICON[k]" :size="13" :stroke-width="2.2" aria-hidden="true" />
                <span class="si__count-text">{{ t(`roadmap.counts.${k}`, { n: kindCount(s.items, k) }) }}</span>
              </span>
            </span>
          </span>
        </button>
      </li>
    </ol>

    <section class="si__about" aria-labelledby="rm-about">
      <h2 id="rm-about" class="si__eyebrow">{{ t('roadmap.about') }}</h2>
      <p v-if="recorded" class="si__note" :lang="recorded.lang" data-testid="roadmap-recorded-note">{{ recorded.text }}</p>
      <p class="si__note si__note--warn" data-testid="roadmap-candidate-note">{{ ti('roadmap.candidateNote') }}</p>
    </section>
  </div>
</template>

<style scoped>
.si {
  display: grid;
  gap: 20px;
  padding: 16px 12px 20px;
}
.si__eyebrow {
  padding-inline: 8px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.si__list {
  display: grid;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
/* the timeline: a line from one stage's number down to the next, at the reading start */
.si__step {
  position: relative;
}
.si__step:not(:last-child)::before {
  content: '';
  position: absolute;
  inset-block: 38px -6px;
  inset-inline-start: 21px;
  border-inline-start: 1px solid rgb(var(--v-theme-border-strong));
}
.si__tab {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  inline-size: 100%;
  padding: 10px 8px;
  border-radius: 10px;
  text-align: start;
  color: rgb(var(--v-theme-ink-2));
  transition: background-color 120ms ease-out;
}
.si__tab:hover {
  background: rgba(var(--v-theme-ink), 0.05);
}
.si__tab[aria-selected='true'] {
  background: rgb(var(--v-theme-selected-bg));
}
.si__n {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 26px;
  block-size: 26px;
  border-radius: 50%;
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.si__tab[aria-selected='true'] .si__n {
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
  box-shadow: none;
}
.si__body {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.si__stage {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.si__title {
  font-size: 0.875rem;
  line-height: 1.4;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
}
.si__counts {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  margin-block-start: 4px;
  font-size: 0.75rem;
}
.si__count {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.si__count-text {
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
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
.si__about {
  display: grid;
  gap: 8px;
  padding-block-start: 16px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.si__note {
  padding-inline: 8px;
  font-size: 0.8125rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.si__note:lang(ar) {
  line-height: 1.65;
}
.si__note--warn {
  color: rgb(var(--v-theme-warning));
}
</style>
