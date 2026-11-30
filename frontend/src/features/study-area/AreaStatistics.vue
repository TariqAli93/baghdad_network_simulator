<script setup lang="ts">
/**
 * Statistics of the shown area and variant (legacy Study area page), from GET .../statistics: counts by height
 * provenance, observation progress, methodology, the site rule and candidate gate (study district), the tallest
 * buildings and the external height-dataset evaluations (aggregate values only; no single-building value of the
 * GlobalBuildingAtlas). The footprint map by provenance or height is the screen's map (fill switch). Configured texts
 * are shown as recorded (English). One section and one table style (Atlas).
 */
import { ChevronRight } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetAreaStatistics } from '@/api/generated/study-areas/study-areas'
import QueryState from '@/features/projects/QueryState.vue'
import { categoryLabel } from '@/features/projects/util'
import { useStudyAreaData } from '@/features/study-area/data'
import { evaluationRows, progress } from '@/features/study-area/statistics'
import { pct } from '@/lib/format'

const emit = defineEmits<{ focusBuilding: [id: string] }>()
const { t, te, locale } = useI18n()
const d = useStudyAreaData()
const q = useGetAreaStatistics(d.areaName, d.variant, { query: { enabled: computed(() => !!d.areaName.value && !!d.variant.value), staleTime: 5 * 60_000 } })
const s = computed(() => q.data.value ?? null)
const category = (c: string) => categoryLabel(c, t, te)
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
    <div v-if="s" class="st" data-testid="area-statistics">
      <section class="at-sec" aria-labelledby="st-counts">
        <h3 id="st-counts" class="at-sec__title">{{ t('studyArea.stats.title') }}</h3>
        <dl class="at-rows">
          <div>
            <dt>{{ t('studyArea.stats.buildings') }}</dt>
            <dd class="num">{{ s.provenance.buildings }}</dd>
          </div>
          <div v-for="c in counts" :key="c.key">
            <dt>{{ t(`studyArea.stats.${c.key}`) }}</dt>
            <dd class="num">{{ c.n }} <span class="st__quiet"><bdi dir="ltr">({{ pct(c.share) ?? '—' }} %)</bdi></span></dd>
          </div>
        </dl>
      </section>

      <details v-if="s.observations" class="at-sec st__det" open>
        <summary><ChevronRight :size="14" class="st__chev" aria-hidden="true" />{{ t('studyArea.stats.observations') }}</summary>
        <ul class="st__groups" data-testid="stats-observations">
          <li v-for="g in s.observations" :key="g.priorities.join()">
            <div class="st__group">
              <bdi dir="ltr" class="st__prio">{{ g.priorities.join(', ') }}</bdi>
              <div class="st__bar" role="progressbar" :aria-valuenow="g.observed" :aria-valuemax="g.required" aria-valuemin="0" :aria-label="g.priorities.join(', ')">
                <span :style="{ inlineSize: `${progress(g.observed, g.required) * 100}%` }" />
              </div>
              <bdi dir="ltr" class="num st__frac">{{ g.observed }} / {{ g.required }}</bdi>
            </div>
            <p class="at-note">{{ t('studyArea.stats.accepted', { methods: g.accepted.map(method).join(locale === 'ar' ? '، ' : ', ') }) }}</p>
          </li>
        </ul>
        <p class="at-note">{{ t('studyArea.stats.observationsNote') }}</p>
      </details>

      <details v-if="s.methodology" class="at-sec st__det">
        <summary><ChevronRight :size="14" class="st__chev" aria-hidden="true" />{{ t('studyArea.stats.methodology') }}</summary>
        <div class="st__wrap">
          <table class="at-table at-table--compact">
            <tbody>
              <tr v-for="r in s.methodology" :key="r.key">
                <td>{{ label('items', r.key, r.item) }}</td>
                <td><bdi dir="ltr" lang="en">{{ r.value }}</bdi></td>
                <td class="st__quiet">{{ label('configurations', r.configuration_key, r.configuration) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <details v-if="s.site_rule" class="at-sec st__det">
        <summary><ChevronRight :size="14" class="st__chev" aria-hidden="true" />{{ t('studyArea.stats.siteRule') }}</summary>
        <div class="st__wrap">
          <table class="at-table at-table--compact">
            <tbody>
              <tr v-for="r in s.site_rule" :key="r.key">
                <td>{{ label('items', r.key, r.item) }}</td>
                <td><bdi dir="ltr" lang="en">{{ r.value }}</bdi></td>
                <td class="st__quiet"><bdi dir="ltr">{{ r.file }}</bdi> · {{ label('configurations', r.configuration_key, r.configuration) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="s.candidates_gate" class="at-note">
          {{ t('studyArea.stats.gate') }}: {{ label('states', s.candidates_gate.state_key, s.candidates_gate.state) }} —
          <bdi dir="ltr" lang="en">{{ s.candidates_gate.detail }}</bdi>
        </p>
      </details>
      <p v-if="!s.study_district" class="at-sec at-note">{{ t('studyArea.stats.studyOnly') }}</p>

      <details class="at-sec st__det">
        <summary><ChevronRight :size="14" class="st__chev" aria-hidden="true" />{{ t('studyArea.stats.tallest') }}</summary>
        <p v-if="s.tallest_restricted" class="at-note at-note--warn" data-testid="stats-tallest-licence">{{ t('studyArea.stats.tallestLicence') }}</p>
        <div class="st__wrap">
          <table class="at-table at-table--compact" data-testid="stats-tallest">
            <thead>
              <tr>
                <th>{{ t('studyArea.stats.building') }}</th>
                <th class="num">{{ t('studyArea.stats.height') }}</th>
                <th>{{ t('studyArea.stats.category') }}</th>
                <th>{{ t('studyArea.stats.source') }}</th>
                <th>{{ t('studyArea.stats.alternatives') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="b in s.tallest" :key="b.building_id">
                <td><button type="button" class="at-link st__id" :title="t('studyArea.stats.focus')" @click="emit('focusBuilding', b.building_id)"><bdi dir="ltr">{{ b.building_id }}</bdi></button></td>
                <td class="num"><bdi dir="ltr">{{ b.height_m.toFixed(1) }} m</bdi></td>
                <td>{{ category(b.category) }}</td>
                <td><bdi dir="ltr">{{ b.source }}</bdi></td>
                <td class="st__quiet"><bdi dir="ltr">{{ b.alternatives.map((a) => `${a.source} ${a.height_m} m`).join('; ') || '—' }}</bdi></td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>

      <details class="at-sec st__det" open>
        <summary><ChevronRight :size="14" class="st__chev" aria-hidden="true" />{{ t('studyArea.stats.external') }}</summary>
        <div v-for="e in s.external" :key="e.dataset" class="st__ext" :data-testid="`stats-external-${e.dataset}`">
          <p class="st__extname"><bdi dir="ltr" lang="en">{{ e.title }}</bdi> <span class="st__quiet">({{ e.licence }})</span></p>
          <p v-if="!e.values" class="at-note">{{ t('studyArea.stats.noEvaluation') }}</p>
          <table v-else class="at-table at-table--compact">
            <tbody>
              <tr v-for="r in evaluationRows(e.values)" :key="r.key">
                <td :title="r.key">{{ label('evaluationKeys', r.key, r.key) }}</td>
                <td class="num"><bdi dir="ltr">{{ r.value }}</bdi></td>
              </tr>
            </tbody>
          </table>
          <p v-if="e.left_out.length" class="at-note">{{ t('studyArea.stats.leftOut', { keys: e.left_out.join(', ') }) }}</p>
        </div>
        <p class="at-note">{{ t('studyArea.stats.externalNote') }} {{ t('studyArea.stats.englishRows') }}</p>
      </details>
    </div>
  </QueryState>
</template>

<style scoped>
.st {
  display: grid;
}
.st__quiet {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.st__det > summary {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  justify-self: start;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  cursor: pointer;
  list-style: none;
}
.st__det > summary::-webkit-details-marker {
  display: none;
}
.st__det > summary:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
[dir='rtl'] .st__chev {
  rotate: 180deg;
}
.st__det[open] .st__chev {
  rotate: 90deg;
}
.st__groups {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.st__group {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8125rem;
}
.st__prio {
  inline-size: 3.5rem;
  font-weight: 600;
}
.st__bar {
  flex: 1;
  block-size: 6px;
  border-radius: 3px;
  overflow: hidden;
  background: rgb(var(--v-theme-surface-sunken));
}
.st__bar > span {
  display: block;
  block-size: 100%;
  background: rgb(var(--v-theme-success));
}
.st__frac {
  color: rgb(var(--v-theme-ink-2));
}
.st__wrap {
  overflow-x: auto;
}
.st__id {
  font-size: 0.75rem;
}
.st__ext {
  display: grid;
  gap: 4px;
}
.st__extname {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
</style>
