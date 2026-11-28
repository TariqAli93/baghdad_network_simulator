<script setup lang="ts">
/**
 * The data-quality report of the shown area and variant, as the data pipeline stored it: building counts by
 * display category, fitness for research with the recorded reasons, the height model, the field-observation
 * worklist and height warnings. Synthetic heights are Synthetic Urban Model estimates, never measurements.
 */
import { ShieldAlert, ShieldCheck } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import { categoryRows } from '@/features/study-area/report'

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
const label = (c: string) => (te(`studyArea.category.${c}`) ? t(`studyArea.category.${c}`) : c)
const note = (c: string) => (te(`studyArea.categoryNote.${c}`) ? t(`studyArea.categoryNote.${c}`) : '')
const pct = (v: number | null) => (v == null ? null : (v * 100).toFixed(1))
</script>

<template>
  <QueryState
    :loading="d.quality.isLoading.value"
    :error="d.quality.error.value"
    :empty="!d.quality.data.value"
    :empty-text="t('studyArea.quality.none')"
    compact
    @retry="d.quality.refetch()"
  >
    <!-- fitness for research -->
    <section class="sec" aria-labelledby="sa-fit">
      <div class="tw:flex tw:items-center tw:gap-2">
        <ShieldCheck v-if="facts.fitForResearch" :size="15" class="tw:shrink-0 tw:text-ok" />
        <ShieldAlert v-else :size="15" class="tw:shrink-0 tw:text-warn" />
        <h3 id="sa-fit" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('studyArea.fit.title') }}</h3>
        <span class="tw:ms-auto tw:text-xs tw:font-medium" :class="facts.fitForResearch ? 'tw:text-ok' : 'tw:text-warn'">
          {{ facts.fitForResearch === null ? t('common.unknown') : facts.fitForResearch ? t('common.yes') : t('common.no') }}
        </span>
      </div>
      <template v-if="facts.notFitReasons.length">
        <p class="tw:mt-1.5 tw:text-2xs tw:text-ink-3">{{ t('studyArea.fit.reasons') }}</p>
        <ul class="tw:list-none tw:mt-0.5 tw:grid tw:gap-0.5 tw:text-2xs tw:text-ink-2 tw:ps-0">
          <li v-for="r in facts.notFitReasons" :key="r" class="reason tw:text-start" dir="ltr" lang="en">{{ r }}</li>
        </ul>
      </template>
      <ul v-if="facts.fitnessNotes.length" class="tw:list-none tw:mt-1 tw:grid tw:gap-0.5 tw:text-2xs tw:text-ink-3 tw:ps-0">
        <li v-for="n in facts.fitnessNotes" :key="n" dir="ltr" lang="en" class="tw:text-start">{{ n }}</li>
      </ul>
    </section>

    <!-- building heights by display category -->
    <section class="sec" aria-labelledby="sa-heights">
      <div class="tw:flex tw:items-baseline tw:justify-between tw:gap-2">
        <h3 id="sa-heights" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('studyArea.quality.title') }}</h3>
        <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.quality.buildings', { n: total.toLocaleString('en') }) }}</span>
      </div>
      <ul class="tw:list-none tw:mt-2 tw:grid tw:gap-2 tw:ps-0">
        <li v-for="r in rows" :key="r.category" :class="{ 'tw:opacity-60': !r.count }">
          <div class="tw:flex tw:items-center tw:gap-2 tw:text-xs">
            <span class="sw" :style="{ background: colors[r.category] ?? 'transparent' }" aria-hidden="true" />
            <span class="tw:min-w-0 tw:flex-1 tw:truncate tw:text-ink">{{ label(r.category) }}</span>
            <span class="num tw:text-ink-2">{{ r.count.toLocaleString('en') }}</span>
            <span class="tw:w-14 tw:text-end"><Qty :value="pct(r.share)" unit="%" /></span>
          </div>
          <div class="bar tw:mt-1" aria-hidden="true"><span :style="{ inlineSize: `${(r.share ?? 0) * 100}%`, background: colors[r.category] ?? 'currentColor' }" /></div>
          <p v-if="note(r.category)" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">{{ note(r.category) }}</p>
        </li>
      </ul>
      <div v-if="facts.heightModel" class="tw:mt-3 tw:text-2xs">
        <div class="tw:text-ink-3">{{ t('studyArea.quality.heightModel') }}</div>
        <div class="tw:mt-0.5 tw:text-ink-2">
          <bdi dir="ltr" class="mono">{{ facts.heightModel.name }}<template v-if="facts.heightModel.scenario"> · {{ facts.heightModel.scenario }}</template></bdi>
          <span v-if="facts.heightModel.seed !== null" class="tw:text-ink-3"> · {{ t('studyArea.quality.seed', { seed: facts.heightModel.seed }) }}</span>
        </div>
        <p v-if="facts.heightModel.approved === false" class="tw:mt-0.5 tw:text-warn">{{ t('studyArea.quality.modelNotApproved') }}</p>
      </div>
      <dl class="kv tw:mt-2 tw:text-2xs">
        <dt>{{ t('studyArea.quality.footprint') }}</dt>
        <dd><Qty :value="facts.footprintAreaM2 == null ? null : (facts.footprintAreaM2 / 1e6).toFixed(3)" unit="km²" /></dd>
        <dt>{{ t('studyArea.quality.builtShare') }}</dt>
        <dd><Qty :value="facts.builtSharePercent?.toFixed(1)" unit="%" /></dd>
      </dl>
    </section>

    <!-- field observations -->
    <section class="sec" aria-labelledby="sa-obs">
      <h3 id="sa-obs" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('studyArea.observations.title') }}</h3>
      <p v-if="!facts.worklist" class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studyArea.observations.none') }}</p>
      <template v-else>
        <div class="tw:mt-1.5 tw:flex tw:items-baseline tw:justify-between tw:gap-2 tw:text-xs">
          <span class="tw:text-ink-2">{{ t('studyArea.observations.progress', { observed: facts.worklist.observed, listed: facts.worklist.listed }) }}</span>
          <Qty :value="(worklistShare * 100).toFixed(0)" unit="%" />
        </div>
        <v-progress-linear :model-value="worklistShare * 100" color="success" bg-color="border-strong" bg-opacity="0.5" class="tw:mt-1" rounded :aria-label="t('studyArea.observations.title')" />
        <p class="tw:mt-1.5 tw:text-2xs tw:text-ink-3">{{ t('studyArea.observations.required') }}</p>
        <dl class="kv tw:mt-1.5 tw:text-2xs">
          <dt>{{ t('studyArea.observations.unmatched') }}</dt>
          <dd class="num">{{ facts.worklist.unmatched }}</dd>
          <dt>{{ t('studyArea.observations.insufficient') }}</dt>
          <dd class="num">{{ facts.worklist.insufficient.length }}</dd>
        </dl>
        <details v-if="facts.worklist.missing.length" class="det tw:mt-2">
          <summary class="tw:text-2xs tw:text-ink-2">{{ t('studyArea.observations.missing', { n: facts.worklist.missing.length }) }}</summary>
          <ul class="tw:list-none tw:mt-1 tw:grid tw:max-h-56 tw:gap-px tw:overflow-auto tw:ps-0">
            <li v-for="id in facts.worklist.missing" :key="id">
              <button type="button" class="idbtn mono tw:w-full tw:rounded-sm tw:px-1.5 tw:py-0.5 tw:text-start tw:text-2xs!" dir="ltr" :title="t('studyArea.showOnMap')" @click="emit('focusBuilding', id)">{{ id }}</button>
            </li>
          </ul>
        </details>
      </template>
    </section>

    <!-- height warnings -->
    <section v-if="facts.heightWarnings.length" class="sec" aria-labelledby="sa-warn">
      <details class="det">
        <summary id="sa-warn" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('studyArea.quality.warnings', { n: facts.heightWarnings.length }) }}</summary>
        <ul class="tw:list-none tw:mt-1 tw:grid tw:gap-1 tw:ps-0">
          <li v-for="w in facts.heightWarnings" :key="w.buildingId + w.warning" class="tw:text-2xs">
            <button type="button" class="idbtn mono tw:rounded-sm tw:px-1 tw:text-2xs!" dir="ltr" @click="emit('focusBuilding', w.buildingId)">{{ w.buildingId }}</button>
            <span class="tw:block tw:ps-1 tw:text-ink-2 tw:text-start" dir="ltr" lang="en">{{ w.warning }}</span>
          </li>
        </ul>
      </details>
    </section>
  </QueryState>
</template>

<style scoped>
/* no Preflight: browsers indent <dd> by default */
dd {
  margin: 0;
}
.sec {
  padding: 10px 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 2px;
  flex: none;
  border: 1px solid rgb(var(--v-theme-border-strong));
}
.bar {
  block-size: 3px;
  border-radius: 2px;
  background: rgb(var(--v-theme-border));
  overflow: hidden;
}
.bar > span {
  display: block;
  block-size: 100%;
}
.kv {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 4px 12px;
}
.kv dt {
  color: rgb(var(--v-theme-ink-3));
}
.kv dd {
  color: rgb(var(--v-theme-ink-2));
  min-inline-size: 0;
}
.det summary {
  cursor: pointer;
}
.idbtn {
  color: rgb(var(--v-theme-primary));
}
.idbtn:hover {
  background: rgb(var(--v-theme-surface-variant));
}
:global(html[dir='rtl']) .idbtn {
  text-align: right;
}
</style>
