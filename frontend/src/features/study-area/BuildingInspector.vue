<script setup lang="ts">
/**
 * Full height provenance of the selected building (GET .../buildings/{id}): the record as buildings.geojson
 * holds it — value, category, source, method, reference, uncertainty, alternatives and warnings, the original OSM
 * values. A synthetic or placeholder height is labelled as such, never presented as a measurement. Below it the
 * building's observation (A12): recorded apart from the scene, never changing its recorded height.
 */
import { Building2, ClipboardList, LocateFixed } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetBuilding } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import Qty from '@/components/Qty.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { categoryLabel } from '@/features/projects/util'
import { useStudyAreaData } from '@/features/study-area/data'
import { useAreaObservations } from '@/features/study-area/observationData'
import ObservationEditor from '@/features/study-area/ObservationEditor.vue'
import { useStudyAreaStore } from '@/features/study-area/store'

const emit = defineEmits<{ focus: [id: string] }>()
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
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:h-[34px] tw:shrink-0 tw:items-center tw:border-b tw:border-line tw:px-3 tw:text-xs tw:font-semibold tw:text-ink-2">
      {{ t('studyArea.inspector.title') }}
    </div>

    <p v-if="!store.selectedBuilding" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studyArea.inspector.empty') }}</p>
    <p v-else-if="notFound" class="tw:p-4 tw:text-xs tw:text-ink-3">{{ t('studyArea.inspector.notFound') }}</p>
    <div v-else class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <QueryState :loading="q.isLoading.value" :error="q.error.value" compact @retry="q.refetch()">
        <div v-if="q.data.value" class="tw:p-3">
          <div class="tw:mb-2 tw:flex tw:items-center tw:gap-2">
            <Building2 :size="16" class="tw:shrink-0 tw:text-ink-2" />
            <h2 class="tw:text-sm tw:font-semibold">{{ t('studyArea.inspector.building') }}</h2>
            <div class="tw:flex-1" />
            <v-btn icon size="x-small" variant="text" :aria-label="t('studyArea.showOnMap')" :title="t('studyArea.showOnMap')" @click="emit('focus', id)"><LocateFixed :size="14" /></v-btn>
          </div>
          <bdi dir="ltr" class="mono tw:block tw:break-all tw:text-xs! tw:text-ink">{{ q.data.value.id }}</bdi>

          <div class="tw:mt-3 tw:flex tw:items-baseline tw:gap-3">
            <span class="tw:text-lg tw:font-semibold tw:leading-none"><Qty :value="num(p.height_m, 1)" unit="m" /></span>
            <span class="cat tw:inline-flex tw:items-center tw:gap-1.5 tw:rounded-sm tw:px-1.5 tw:text-2xs tw:font-medium">
              <span class="cat__sw" :style="{ background: color }" aria-hidden="true" />{{ catLabel(category) }}
            </span>
          </div>
          <p v-if="category === 'synthetic'" class="callout tw:mt-2">{{ t('studyArea.inspector.synthetic') }}</p>
          <p v-else-if="category === 'placeholder'" class="callout tw:mt-2">{{ t('studyArea.inspector.placeholder') }}</p>
          <p v-if="onWorklist" class="tw:mt-2 tw:flex tw:items-center tw:gap-1.5 tw:text-2xs tw:text-warn">
            <ClipboardList :size="13" aria-hidden="true" />{{ t('studyArea.inspector.worklist') }}
          </p>

          <dl class="kv tw:mt-3 tw:text-xs">
            <dt>{{ t('studyArea.inspector.recordedCategory') }}</dt>
            <dd><bdi dir="ltr" class="mono">{{ text(p.height_category) ?? '—' }}</bdi></dd>
            <dt>{{ t('studyArea.inspector.source') }}</dt>
            <dd class="tw:break-all"><bdi dir="ltr" class="mono">{{ text(p.height_source) ?? '—' }}</bdi></dd>
            <dt>{{ t('studyArea.inspector.uncertainty') }}</dt>
            <dd><Qty :value="num(p.height_uncertainty_m, 1)" unit="m" /></dd>
            <dt>{{ t('studyArea.inspector.footprint') }}</dt>
            <dd><Qty :value="num(p.footprint_area_m2, 0)" unit="m²" /></dd>
            <dt>{{ t('studyArea.inspector.heightTag') }}</dt>
            <dd><bdi dir="ltr" class="mono">{{ text(p.original_height_tag) ?? '—' }}</bdi></dd>
            <dt>{{ t('studyArea.inspector.levelsTag') }}</dt>
            <dd><bdi dir="ltr" class="mono">{{ text(p.original_levels_tag) ?? '—' }}</bdi></dd>
            <dt>{{ t('studyArea.inspector.conflict') }}</dt>
            <dd>{{ p.height_conflict === true ? t('common.yes') : p.height_conflict === false ? t('common.no') : '—' }}</dd>
            <template v-for="[k, v] in tags" :key="k">
              <dt><bdi dir="ltr" class="mono">{{ k }}</bdi></dt>
              <dd class="tw:break-all"><bdi dir="ltr" class="mono">{{ v }}</bdi></dd>
            </template>
          </dl>

          <div class="tw:mt-3 tw:text-2xs tw:text-ink-3">{{ t('studyArea.inspector.method') }}</div>
          <p class="rec tw:mt-0.5 tw:text-2xs tw:text-ink-2 tw:text-start" dir="ltr" lang="en">{{ text(p.height_method) ?? '—' }}</p>
          <div class="tw:mt-2 tw:text-2xs tw:text-ink-3">{{ t('studyArea.inspector.reference') }}</div>
          <p class="rec tw:mt-0.5 tw:text-2xs tw:text-ink-2 tw:break-all tw:text-start" dir="ltr" lang="en">{{ text(p.height_reference) ?? '—' }}</p>

          <h3 class="tw:mt-4 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.inspector.alternatives', { n: alternatives.length }) }}</h3>
          <p v-if="!alternatives.length" class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studyArea.inspector.noAlternatives') }}</p>
          <ul v-else class="tw:list-none tw:mt-1.5 tw:grid tw:gap-1.5 tw:ps-0">
            <li v-for="(a, i) in alternatives" :key="i" class="alt tw:rounded-control tw:px-2 tw:py-1.5 tw:text-2xs">
              <div class="tw:flex tw:items-baseline tw:gap-2">
                <span class="tw:text-xs tw:font-medium"><Qty :value="a.height" unit="m" /></span>
                <span v-if="a.category" class="tw:text-ink-2">{{ catLabel(a.category) }}</span>
                <bdi dir="ltr" class="mono tw:ms-auto tw:truncate tw:text-ink-3">{{ a.source ?? '' }}</bdi>
              </div>
              <p v-if="a.method" class="rec tw:mt-0.5 tw:text-ink-2 tw:text-start" dir="ltr" lang="en">{{ a.method }}</p>
              <p v-if="a.reference" class="rec tw:mt-0.5 tw:break-all tw:text-ink-3 tw:text-start" dir="ltr" lang="en">{{ a.reference }}</p>
            </li>
          </ul>

          <template v-if="warnings.length">
            <h3 class="tw:mt-4 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.inspector.warnings') }}</h3>
            <ul class="tw:list-none tw:mt-1 tw:grid tw:gap-0.5 tw:ps-0">
              <li v-for="w in warnings" :key="w" class="rec tw:text-2xs tw:text-warn tw:text-start" dir="ltr" lang="en">{{ w }}</li>
            </ul>
          </template>

          <ObservationEditor :building-id="id" :current="obs.byBuilding.value.get(id) ?? null" :worklist-priority="listed?.priority ?? null" :accepted="listed?.accepted ?? null" />
        </div>
      </QueryState>
    </div>
  </div>
</template>

<style scoped>
/* no Preflight: browsers indent <dd> by default */
dd {
  margin: 0;
}
.kv {
  display: grid;
  grid-template-columns: minmax(6rem, auto) 1fr;
  gap: 5px 12px;
}
.kv dt {
  color: rgb(var(--v-theme-ink-3));
}
.kv dd {
  min-inline-size: 0;
}
.cat {
  color: rgb(var(--v-theme-ink));
  border: 1px solid rgb(var(--v-theme-border));
}
.cat__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 2px;
}
.callout {
  font-size: 0.6875rem;
  line-height: 1rem;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
  border-radius: 4px;
  padding: 6px 8px;
}
.alt {
  border: 1px solid rgb(var(--v-theme-border));
}
</style>
