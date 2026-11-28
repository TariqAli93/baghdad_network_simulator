<script setup lang="ts">
/**
 * Statistics of the shown area and variant (legacy Study area page), from GET .../statistics: counts by height
 * provenance, observation progress, methodology, the site rule and candidate gate (study district), the tallest
 * buildings and the external height-dataset evaluations (aggregate values only; no single-building value of the
 * GlobalBuildingAtlas). The footprint map by provenance or height is the screen's map (fill toggle). Configured
 * texts are shown as recorded (English).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetAreaStatistics } from '@/api/generated/study-areas/study-areas'
import Qty from '@/components/Qty.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import { evaluationRows, progress } from '@/features/study-area/statistics'
import '@/features/analysis/sheet.css'

const emit = defineEmits<{ focusBuilding: [id: string] }>()
const { t, te, locale } = useI18n()
const d = useStudyAreaData()
const q = useGetAreaStatistics(d.areaName, d.variant, { query: { enabled: computed(() => !!d.areaName.value && !!d.variant.value), staleTime: 5 * 60_000 } })
const s = computed(() => q.data.value ?? null)
const pct = (v: number | null | undefined) => (v == null ? null : (v * 100).toFixed(1))
const category = (c: string) => (te(`studyArea.category.${c}`) ? t(`studyArea.category.${c}`) : c)
/** a translated label for a recorded text with a key; the recorded (English) text when no translation exists */
const label = (group: string, key: string | undefined | null, recorded: string | undefined) =>
  key && te(`studyArea.stats.${group}.${key}`) ? t(`studyArea.stats.${group}.${key}`) : (recorded ?? '—')
const method = (m: string) => (te(`studyArea.observation.methods.${m}`) ? t(`studyArea.observation.methods.${m}`) : m.replace(/_/g, ' '))
const counts = computed(() =>
  s.value
    ? (['documented', 'synthetic', 'placeholder'] as const).map((k) => ({ key: k, n: s.value!.provenance[k], share: s.value!.provenance.shares[k] ?? null }))
    : [],
)
</script>

<template>
  <QueryState :loading="q.isLoading.value" :error="q.error.value" :empty="!s" compact @retry="q.refetch()">
    <div v-if="s" class="tw:grid tw:text-xs" data-testid="area-statistics">
      <section class="sec" aria-labelledby="st-counts">
        <h3 id="st-counts" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('studyArea.stats.title') }}</h3>
        <dl class="an-kv tw:mt-1.5">
          <dt>{{ t('studyArea.stats.buildings') }}</dt>
          <dd><Qty :value="s.provenance.buildings" /></dd>
          <template v-for="c in counts" :key="c.key">
            <dt>{{ t(`studyArea.stats.${c.key}`) }}</dt>
            <dd><Qty :value="c.n" /> <span class="tw:text-ink-3">(<Qty :value="pct(c.share)" unit="%" />)</span></dd>
          </template>
        </dl>
      </section>

      <details v-if="s.observations" class="sec" open>
        <summary class="tw:font-semibold tw:text-ink">{{ t('studyArea.stats.observations') }}</summary>
        <ul class="tw:mt-1.5 tw:grid tw:list-none tw:gap-1.5 tw:ps-0" data-testid="stats-observations">
          <li v-for="g in s.observations" :key="g.priorities.join()">
            <div class="tw:flex tw:items-center tw:gap-2">
              <bdi dir="ltr" class="mono tw:w-14">{{ g.priorities.join(', ') }}</bdi>
              <div class="bar tw:flex-1" role="progressbar" :aria-valuenow="g.observed" :aria-valuemax="g.required" aria-valuemin="0">
                <span :style="{ inlineSize: `${progress(g.observed, g.required) * 100}%` }" />
              </div>
              <bdi dir="ltr" class="num tw:text-ink-2">{{ g.observed }} / {{ g.required }}</bdi>
            </div>
            <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.accepted', { methods: g.accepted.map(method).join(locale === 'ar' ? '، ' : ', ') }) }}</p>
          </li>
        </ul>
        <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.observationsNote') }}</p>
      </details>

      <details v-if="s.methodology" class="sec">
        <summary class="tw:font-semibold tw:text-ink">{{ t('studyArea.stats.methodology') }}</summary>
        <table class="an-table tw:mt-1.5">
          <tbody>
            <tr v-for="r in s.methodology" :key="r.key">
              <td>{{ label('items', r.key, r.item) }}</td>
              <td><bdi dir="ltr" lang="en">{{ r.value }}</bdi></td>
              <td class="tw:text-ink-3">{{ label('configurations', r.configuration_key, r.configuration) }}</td>
            </tr>
          </tbody>
        </table>
      </details>

      <details v-if="s.site_rule" class="sec">
        <summary class="tw:font-semibold tw:text-ink">{{ t('studyArea.stats.siteRule') }}</summary>
        <table class="an-table tw:mt-1.5">
          <tbody>
            <tr v-for="r in s.site_rule" :key="r.key">
              <td>{{ label('items', r.key, r.item) }}</td>
              <td><bdi dir="ltr" lang="en">{{ r.value }}</bdi></td>
              <td class="tw:text-ink-3"><bdi dir="ltr" class="mono">{{ r.file }}</bdi> · {{ label('configurations', r.configuration_key, r.configuration) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-if="s.candidates_gate" class="tw:mt-1 tw:text-2xs tw:text-ink-2">
          {{ t('studyArea.stats.gate') }}: {{ label('states', s.candidates_gate.state_key, s.candidates_gate.state) }} —
          <bdi dir="ltr" lang="en">{{ s.candidates_gate.detail }}</bdi>
        </p>
      </details>
      <p v-if="!s.study_district" class="sec tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.studyOnly') }}</p>

      <details class="sec">
        <summary class="tw:font-semibold tw:text-ink">{{ t('studyArea.stats.tallest') }}</summary>
        <p v-if="s.tallest_restricted" class="tw:mt-1 tw:text-2xs tw:text-warn" data-testid="stats-tallest-licence">{{ t('studyArea.stats.tallestLicence') }}</p>
        <div class="tw:overflow-x-auto">
          <table class="an-table tw:mt-1.5" data-testid="stats-tallest">
            <thead>
              <tr><th>#</th><th class="an-num">{{ t('studyArea.stats.height') }}</th><th>{{ t('studyArea.stats.category') }}</th><th>{{ t('studyArea.stats.source') }}</th><th>{{ t('studyArea.stats.alternatives') }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="b in s.tallest" :key="b.building_id">
                <td><button type="button" class="link" :title="t('studyArea.stats.focus')" @click="emit('focusBuilding', b.building_id)"><bdi dir="ltr" class="mono">{{ b.building_id }}</bdi></button></td>
                <td class="an-num"><Qty :value="b.height_m" :digits="1" unit="m" /></td>
                <td>{{ category(b.category) }}</td>
                <td><bdi dir="ltr" class="mono">{{ b.source }}</bdi></td>
                <td><bdi dir="ltr" class="mono tw:text-ink-3">{{ b.alternatives.map((a) => `${a.source} ${a.height_m} m`).join('; ') || '—' }}</bdi></td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <details class="sec" open>
        <summary class="tw:font-semibold tw:text-ink">{{ t('studyArea.stats.external') }}</summary>
        <div v-for="e in s.external" :key="e.dataset" class="tw:mt-1.5" :data-testid="`stats-external-${e.dataset}`">
          <p class="tw:font-medium tw:text-ink-2"><bdi dir="ltr" lang="en">{{ e.title }}</bdi> <span class="tw:text-2xs tw:text-ink-3">({{ e.licence }})</span></p>
          <p v-if="!e.values" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.noEvaluation') }}</p>
          <table v-else class="an-table">
            <tbody>
              <tr v-for="r in evaluationRows(e.values)" :key="r.key">
                <td :title="r.key">{{ label('evaluationKeys', r.key, r.key) }}</td><td><bdi dir="ltr" class="num">{{ r.value }}</bdi></td>
              </tr>
            </tbody>
          </table>
          <p v-if="e.left_out.length" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.leftOut', { keys: e.left_out.join(', ') }) }}</p>
        </div>
        <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studyArea.stats.externalNote') }} {{ t('studyArea.stats.englishRows') }}</p>
      </details>
    </div>
  </QueryState>
</template>

<style scoped>
.sec {
  padding: 0.625rem 0.75rem;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
summary {
  cursor: pointer;
}
.bar {
  block-size: 4px;
  border-radius: 2px;
  background: rgb(var(--v-theme-surface-variant));
  overflow: hidden;
}
.bar span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-primary));
}
.link {
  color: rgb(var(--v-theme-primary));
}
</style>
