<script setup lang="ts">
/**
 * The data-quality report of the shown area and variant, as the data pipeline stored it: fitness for research with
 * the recorded reasons, building counts by display category (the recorded share as a bar in the backend's category
 * colour), the height model, the field-observation worklist and height warnings. Synthetic heights are Synthetic Urban
 * Model estimates, never measurements.
 */
import { ChevronRight, ShieldAlert, ShieldCheck } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import QueryState from '@/features/projects/QueryState.vue'
import { categoryLabel } from '@/features/projects/util'
import { useStudyAreaData } from '@/features/study-area/data'
import { isolateRuns } from '@/features/roadmap/isolate'
import { categoryRows, reasonText } from '@/features/study-area/report'
import { pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const emit = defineEmits<{ focusBuilding: [id: string] }>()
const { t, te } = useI18n()
const d = useStudyAreaData()

const total = computed(() => d.quality.data.value?.buildings ?? 0)
const rows = computed(() => categoryRows(d.quality.data.value?.display_category_counts, total.value))
const colors = computed(() => (d.presentation.data.value?.height_category_colors ?? {}) as Record<string, string>)
const facts = d.facts
const worklistShare = computed(() => {
  const w = facts.value.worklist
  return w && w.listed > 0 ? w.observed / w.listed : 0
})
const label = (c: string) => categoryLabel(c, t, te)
const note = (c: string) => (te(`studyArea.categoryNote.${c}`) ? t(`studyArea.categoryNote.${c}`) : '')
const ui = useUiStore()
/** the recorded reasons, translated at display time when known (their numbers isolated in Arabic), else as recorded */
const reasons = computed(() =>
  facts.value.notFitReasons.map((r) => {
    const x = reasonText(r, t, ui.lang)
    return { key: r, text: x.translated && ui.lang === 'ar' ? isolateRuns(x.text) : x.text, recorded: !x.translated }
  }),
)
</script>

<template>
  <QueryState :loading="d.quality.isLoading.value" :error="d.quality.error.value" :empty="!d.quality.data.value" :empty-text="t('studyArea.quality.none')" compact @retry="d.quality.refetch()">
    <!-- fitness for research -->
    <section class="at-sec" aria-labelledby="sa-fit">
      <div class="qr__fit" :class="facts.fitForResearch ? 'qr__fit--ok' : 'qr__fit--warn'">
        <component :is="facts.fitForResearch ? ShieldCheck : ShieldAlert" :size="18" aria-hidden="true" />
        <h3 id="sa-fit" class="qr__fit-title">{{ t('studyArea.fit.title') }}</h3>
        <span class="qr__fit-val">{{ facts.fitForResearch === null ? t('common.unknown') : facts.fitForResearch ? t('common.yes') : t('common.no') }}</span>
      </div>
      <template v-if="facts.notFitReasons.length">
        <p class="at-note">{{ t('studyArea.fit.reasons') }}</p>
        <ul class="qr__rec">
          <li v-for="r in reasons" :key="r.key" :dir="r.recorded ? 'ltr' : undefined" :lang="r.recorded ? 'en' : undefined">{{ r.text }}</li>
        </ul>
      </template>
      <ul v-if="facts.fitnessNotes.length" class="qr__rec qr__rec--quiet">
        <li v-for="n in facts.fitnessNotes" :key="n" dir="ltr" lang="en">{{ n }}</li>
      </ul>
    </section>

    <!-- building heights by display category -->
    <section class="at-sec" aria-labelledby="sa-heights">
      <div class="qr__head">
        <h3 id="sa-heights" class="at-sec__title">{{ t('studyArea.quality.title') }}</h3>
        <span class="at-note num">{{ t('studyArea.quality.buildings', { n: total.toLocaleString('en') }) }}</span>
      </div>
      <ul class="qr__cats">
        <li v-for="r in rows" :key="r.category" :class="{ 'qr__cat--none': !r.count }">
          <div class="qr__cat">
            <span class="qr__sw" :style="{ background: colors[r.category] ?? 'transparent' }" aria-hidden="true" />
            <span class="qr__name">{{ label(r.category) }}</span>
            <bdi dir="ltr" class="qr__n num">{{ r.count.toLocaleString('en') }}</bdi>
            <bdi dir="ltr" class="qr__pc num">{{ pct(r.share) ?? '—' }} %</bdi>
          </div>
          <div class="qr__bar" aria-hidden="true"><span :style="{ inlineSize: `${(r.share ?? 0) * 100}%`, background: colors[r.category] ?? 'currentColor' }" /></div>
          <p v-if="note(r.category)" class="at-note">{{ note(r.category) }}</p>
        </li>
      </ul>
      <dl class="at-rows">
        <div v-if="facts.heightModel">
          <dt>{{ t('studyArea.quality.heightModel') }}</dt>
          <dd>
            <bdi dir="ltr">{{ facts.heightModel.name }}<template v-if="facts.heightModel.scenario"> · {{ facts.heightModel.scenario }}</template></bdi>
            <span v-if="facts.heightModel.seed !== null" class="qr__quiet"> · {{ t('studyArea.quality.seed', { seed: facts.heightModel.seed }) }}</span>
          </dd>
        </div>
        <div>
          <dt>{{ t('studyArea.quality.footprint') }}</dt>
          <dd><bdi dir="ltr" class="num">{{ facts.footprintAreaM2 == null ? '—' : `${(facts.footprintAreaM2 / 1e6).toFixed(3)} km²` }}</bdi></dd>
        </div>
        <div>
          <dt>{{ t('studyArea.quality.builtShare') }}</dt>
          <dd><bdi dir="ltr" class="num">{{ facts.builtSharePercent == null ? '—' : `${facts.builtSharePercent.toFixed(1)} %` }}</bdi></dd>
        </div>
      </dl>
      <p v-if="facts.heightModel?.approved === false" class="at-callout at-callout--warn">{{ t('studyArea.quality.modelNotApproved') }}</p>
    </section>

    <!-- field observations -->
    <section class="at-sec" aria-labelledby="sa-obs">
      <h3 id="sa-obs" class="at-sec__title">{{ t('studyArea.observations.title') }}</h3>
      <p v-if="!facts.worklist" class="at-note">{{ t('studyArea.observations.none') }}</p>
      <template v-else>
        <div class="qr__prog">
          <span>{{ t('studyArea.observations.progress', { observed: facts.worklist.observed, listed: facts.worklist.listed, insufficient: facts.worklist.insufficient.length }) }}</span>
          <bdi dir="ltr" class="qr__pc num">{{ (worklistShare * 100).toFixed(0) }} %</bdi>
        </div>
        <div class="qr__bar qr__bar--obs" role="progressbar" :aria-valuenow="facts.worklist.observed" aria-valuemin="0" :aria-valuemax="facts.worklist.listed" :aria-label="t('studyArea.observations.title')">
          <span :style="{ inlineSize: `${worklistShare * 100}%` }" />
        </div>
        <dl class="at-rows">
          <div>
            <dt>{{ t('studyArea.observations.unmatched') }}</dt>
            <dd class="num">{{ facts.worklist.unmatched }}</dd>
          </div>
          <div>
            <dt>{{ t('studyArea.observations.insufficient') }}</dt>
            <dd class="num">{{ facts.worklist.insufficient.length }}</dd>
          </div>
        </dl>
        <details v-if="facts.worklist.missing.length" class="qr__det">
          <summary><ChevronRight :size="14" class="qr__chev" aria-hidden="true" />{{ t('studyArea.observations.missing', { n: facts.worklist.missing.length }) }}</summary>
          <ul class="qr__ids">
            <li v-for="id in facts.worklist.missing" :key="id">
              <button type="button" class="qr__id" dir="ltr" :title="t('studyArea.showOnMap')" @click="emit('focusBuilding', id)">{{ id }}</button>
            </li>
          </ul>
        </details>
      </template>
    </section>

    <!-- height warnings -->
    <section v-if="facts.heightWarnings.length" class="at-sec" aria-labelledby="sa-warn">
      <details class="qr__det">
        <summary id="sa-warn"><ChevronRight :size="14" class="qr__chev" aria-hidden="true" />{{ t('studyArea.quality.warnings', { n: facts.heightWarnings.length }) }}</summary>
        <ul class="qr__warns">
          <li v-for="w in facts.heightWarnings" :key="w.buildingId + w.warning">
            <button type="button" class="qr__id" dir="ltr" :title="t('studyArea.showOnMap')" @click="emit('focusBuilding', w.buildingId)">{{ w.buildingId }}</button>
            <span dir="ltr" lang="en">{{ w.warning }}</span>
          </li>
        </ul>
      </details>
    </section>
  </QueryState>
</template>

<style scoped>
.qr__fit {
  display: flex;
  align-items: center;
  gap: 8px;
}
.qr__fit--ok {
  color: rgb(var(--v-theme-success));
}
.qr__fit--warn {
  color: rgb(var(--v-theme-warning));
}
.qr__fit-title {
  flex: 1;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.qr__fit-val {
  font-size: 0.875rem;
  font-weight: 600;
}
.qr__rec {
  display: grid;
  gap: 2px;
  margin: 0;
  padding-inline-start: 16px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
}
.qr__rec--quiet {
  color: rgb(var(--v-theme-ink-3));
}
.qr__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.qr__cats {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}
/* a category with no buildings: quieter text in tokens that keep >= 4.5:1 (design-system.md 1.1), a regular-weight
   share and an empty bar, never dimmed by opacity */
.qr__cat--none .qr__name {
  color: rgb(var(--v-theme-ink-2));
}
.qr__cat--none .qr__n,
.qr__cat--none .qr__pc {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.qr__cat {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8125rem;
}
.qr__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  flex: none;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.2);
}
.qr__name {
  flex: 1;
  min-inline-size: 0;
  color: rgb(var(--v-theme-ink));
}
.qr__n {
  color: rgb(var(--v-theme-ink-2));
}
.qr__pc {
  min-inline-size: 3.5rem;
  text-align: end;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.qr__bar {
  block-size: 4px;
  margin-block-start: 4px;
  border-radius: 2px;
  overflow: hidden;
  background: rgb(var(--v-theme-surface-sunken));
}
.qr__bar > span {
  display: block;
  block-size: 100%;
}
.qr__bar--obs {
  block-size: 6px;
}
.qr__bar--obs > span {
  background: rgb(var(--v-theme-success));
}
.qr__quiet {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.qr__prog {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.qr__det summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  cursor: pointer;
  list-style: none;
}
.qr__det summary::-webkit-details-marker {
  display: none;
}
.qr__det summary:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
[dir='rtl'] .qr__chev {
  rotate: 180deg;
}
.qr__det[open] .qr__chev {
  rotate: 90deg;
}
.qr__ids {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  max-block-size: 14rem;
  overflow: auto;
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
}
.qr__id {
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 0.75rem;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-variant));
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.5);
  text-underline-offset: 2px;
}
.qr__id:hover {
  background: rgb(var(--v-theme-selected-bg));
}
.qr__warns {
  display: grid;
  gap: 6px;
  margin: 6px 0 0;
  padding: 0;
  list-style: none;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
}
.qr__warns li {
  display: grid;
  justify-items: start;
  gap: 2px;
}
</style>
