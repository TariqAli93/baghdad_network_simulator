<script setup lang="ts">
/**
 * Full height provenance of the selected building (GET .../buildings/{id}), the body of the Study Area's building
 * sheet: the record as buildings.geojson holds it — value, category, source, method, reference, uncertainty,
 * alternatives and warnings, the original OSM values. A synthetic or placeholder height is labelled as such, never
 * presented as a measurement. Below it the building's observation (A12): recorded apart from the scene, never changing
 * its recorded height.
 */
import { ClipboardList } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import KeyFigure from '@/components/KeyFigure.vue'
import StateBlock from '@/components/StateBlock.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { categoryLabel } from '@/features/projects/util'
import { useStudyAreaData } from '@/features/study-area/data'
import { useAreaObservations } from '@/features/study-area/observationData'
import ObservationEditor from '@/features/study-area/ObservationEditor.vue'
import { useStudyAreaStore } from '@/features/study-area/store'

const { t, te } = useI18n()
const store = useStudyAreaStore()
const d = useStudyAreaData()

const id = computed(() => store.selectedBuilding ?? '')
const q = useGetBuilding(d.areaName, d.variant, id, { query: { enabled: computed(() => !!store.selectedBuilding && !!d.variant.value), staleTime: Infinity } })
const notFound = computed(() => q.error.value instanceof ApiError && q.error.value.status === 404)
const p = computed(() => (q.data.value?.properties ?? {}) as Record<string, unknown>)
const category = computed(() => q.data.value?.display_category ?? '')
const color = computed(() => ((d.presentation.data.value?.height_category_colors ?? {}) as Record<string, string>)[category.value] ?? 'transparent')
const onWorklist = computed(() => !!d.facts.value.worklist?.missing.includes(id.value))
const obs = useAreaObservations()
/** the building on the configured worklist (priority, accepted method classes), if it is listed */
const listed = computed(() => obs.worklist.data.value?.items.find((i) => i.building_id === id.value) ?? null)

function text(v: unknown): string | null {
  if (v === null || v === undefined || v === '') return null
  return typeof v === 'string' ? v : JSON.stringify(v)
}
function num(v: unknown, digits: number): string | null {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(digits) : null
}
interface Alternative {
  height: string | null
  category: string | null
  source: string | null
  method: string | null
  reference: string | null
}
const alternatives = computed<Alternative[]>(() => {
  const list = p.value.height_alternatives
  if (!Array.isArray(list)) return []
  return list.map((a) => {
    const o = (a ?? {}) as Record<string, unknown>
    return { height: num(o.height_m, 1), category: text(o.category), source: text(o.source), method: text(o.method), reference: text(o.reference) }
  })
})
const warnings = computed(() => (Array.isArray(p.value.height_warnings) ? p.value.height_warnings.map((w) => text(w) ?? '') : []))
const tags = computed(() => {
  const s = p.value.structure_tags
  return s && typeof s === 'object' && !Array.isArray(s) ? Object.entries(s as Record<string, unknown>).map(([k, v]) => [k, text(v) ?? '—'] as const) : []
})
const catLabel = (c: string) => categoryLabel(c, t, te)
const unc = computed(() => num(p.value.height_uncertainty_m, 1))
</script>

<template>
  <StateBlock v-if="notFound" kind="empty" :title="t('studyArea.inspector.notFound')" compact plain class="bi__state" />
  <div v-else class="bi">
    <QueryState :loading="q.isLoading.value" :error="q.error.value" compact @retry="q.refetch()">
      <template v-if="q.data.value">
        <section class="at-sec">
          <div class="bi__fig">
            <KeyFigure :label="t('studyArea.inspector.height')" :value="num(p.height_m, 1)" unit="m" />
            <span class="bi__cat">
              <span class="bi__sw" :style="{ background: color }" aria-hidden="true" />{{ catLabel(category) }}
            </span>
          </div>
          <p v-if="category === 'synthetic'" class="at-callout at-callout--custom">{{ t('studyArea.inspector.synthetic') }}</p>
          <p v-else-if="category === 'placeholder'" class="at-callout at-callout--warn">{{ t('studyArea.inspector.placeholder') }}</p>
          <p v-if="onWorklist" class="at-note at-note--warn bi__line"><ClipboardList :size="14" aria-hidden="true" />{{ t('studyArea.inspector.worklist') }}</p>
        </section>

        <section class="at-sec" :aria-label="t('studyArea.inspector.provenance')">
          <dl class="at-rows">
            <div>
              <dt>{{ t('studyArea.inspector.recordedCategory') }}</dt>
              <dd><bdi dir="ltr">{{ text(p.height_category) ?? '—' }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.source') }}</dt>
              <dd><bdi dir="ltr">{{ text(p.height_source) ?? '—' }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.uncertainty') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ unc === null ? '—' : `± ${unc} m` }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.footprint') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ num(p.footprint_area_m2, 0) ?? '—' }} m²</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.heightTag') }}</dt>
              <dd><bdi dir="ltr">{{ text(p.original_height_tag) ?? '—' }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.levelsTag') }}</dt>
              <dd><bdi dir="ltr">{{ text(p.original_levels_tag) ?? '—' }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.inspector.conflict') }}</dt>
              <dd>{{ p.height_conflict === true ? t('common.yes') : p.height_conflict === false ? t('common.no') : '—' }}</dd>
            </div>
            <div v-for="[k, v] in tags" :key="k">
              <dt><bdi dir="ltr">{{ k }}</bdi></dt>
              <dd><bdi dir="ltr">{{ v }}</bdi></dd>
            </div>
          </dl>
          <div class="bi__rec">
            <span class="at-eyebrow">{{ t('studyArea.inspector.method') }}</span>
            <p dir="ltr" lang="en">{{ text(p.height_method) ?? '—' }}</p>
            <span class="at-eyebrow">{{ t('studyArea.inspector.reference') }}</span>
            <p dir="ltr" lang="en">{{ text(p.height_reference) ?? '—' }}</p>
          </div>
        </section>

        <section class="at-sec" aria-labelledby="bi-alt">
          <h3 id="bi-alt" class="at-sec__title">{{ t('studyArea.inspector.alternatives', { n: alternatives.length }) }}</h3>
          <p v-if="!alternatives.length" class="at-note">{{ t('studyArea.inspector.noAlternatives') }}</p>
          <ul v-else class="bi__alts">
            <li v-for="(a, i) in alternatives" :key="i">
              <div class="bi__altline">
                <bdi dir="ltr" class="bi__alth num">{{ a.height ?? '—' }} m</bdi>
                <span v-if="a.category" class="bi__quiet">{{ catLabel(a.category) }}</span>
                <bdi dir="ltr" class="bi__src">{{ a.source ?? '' }}</bdi>
              </div>
              <p v-if="a.method" dir="ltr" lang="en">{{ a.method }}</p>
              <p v-if="a.reference" dir="ltr" lang="en" class="bi__quiet">{{ a.reference }}</p>
            </li>
          </ul>
          <template v-if="warnings.length">
            <h4 class="bi__sub">{{ t('studyArea.inspector.warnings') }}</h4>
            <ul class="bi__warn">
              <li v-for="w in warnings" :key="w" dir="ltr" lang="en">{{ w }}</li>
            </ul>
          </template>
        </section>

        <section class="at-sec">
          <ObservationEditor :building-id="id" :current="obs.byBuilding.value.get(id) ?? null" :worklist-priority="listed?.priority ?? null" :accepted="listed?.accepted ?? null" />
        </section>
      </template>
    </QueryState>
  </div>
</template>

<style scoped>
.bi__state {
  padding: 16px;
}
.bi__fig {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
}
.bi__cat {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  block-size: 24px;
  padding-inline: 8px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.bi__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.2);
}
.bi__line {
  display: flex;
  align-items: center;
  gap: 6px;
}
.bi__rec {
  display: grid;
  gap: 2px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.bi__rec p {
  margin-block-end: 6px;
  text-align: start;
  overflow-wrap: anywhere;
}
.bi__alts {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.bi__alts li {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
}
.bi__alts p {
  text-align: start;
  overflow-wrap: anywhere;
}
.bi__altline {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.bi__alth {
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.bi__src {
  min-inline-size: 0;
  margin-inline-start: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink-3));
}
.bi__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.bi__sub {
  font-size: 0.8125rem;
  font-weight: 600;
}
.bi__warn {
  display: grid;
  gap: 2px;
  margin: 0;
  padding-inline-start: 16px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-warning));
  text-align: start;
}
</style>
