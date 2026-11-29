<script setup lang="ts">
/**
 * Analysis › Scientific validation, a Folio page. Four categories kept apart: analytical verification, model-to-model
 * (ray tracing vs 3GPP TR 38.901), the MATLAB cross-check (prepared, not executed until a comparison exists) and field
 * measurements (none); then the TR 38.901 evidence, the engine experiments E1–E5, the near-site diagnosis, antenna
 * placement, CPU/GPU agreement and convergence records, and the validation scope of every run. The aside holds the
 * agreement criterion B1 and the MATLAB case packages. States come from the backend (bns); a result is never called
 * validated here, and evidence of one scope never applies to another.
 */
import { CircleCheck, CircleDashed, CircleMinus, FileText } from '@lucide/vue'
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetValidation } from '@/api/generated/analysis/analysis'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import type { ErrorStats, ModelBand } from '@/api/generated/model'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Folio from '@/components/Folio.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { tooltip } from '@/features/analysis/chart'
import MatlabCases from '@/features/analysis/MatlabCases.vue'
import { useAnalysisStore } from '@/features/analysis/store'
import ValidationPathLoss from '@/features/analysis/ValidationPathLoss.vue'
import ValidationRecords from '@/features/analysis/ValidationRecords.vue'
import ValidationScopes from '@/features/analysis/ValidationScopes.vue'
import { db, errorMessage, ghz, stamp } from '@/lib/format'

const { t } = useI18n()
const theme = useTheme()
const store = useAnalysisStore()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }
const validation = useGetValidation({ query: { staleTime: 60_000 } })
const areas = useListStudyAreas({ query: { staleTime: 5 * 60_000 } })
const technologies = useListTechnologies({ query: FOREVER })
const presentation = useGetPresentation({ query: FOREVER })
const v = computed(() => validation.data.value ?? null)

// ------------------------------------------------------------------ categories (states from the record)
type State = 'done' | 'prepared' | 'none' | 'documented'
const categories = computed(() => {
  const data = v.value
  if (!data) return []
  const tr = data.tr38901
  const cases = data.matlab
  const compared = cases.filter((c) => c.status === 'compared')
  return [
    { key: 'analytical', state: 'documented' as State, stateText: t('analysis.validation.categories.analyticalState'), evidence: t('analysis.validation.categories.analyticalEvidence') },
    {
      key: 'model',
      state: (tr.length ? 'done' : 'none') as State,
      stateText: tr.length ? t('analysis.validation.categories.modelExecuted') : t('analysis.validation.categories.modelNone'),
      evidence: tr.length ? t('analysis.validation.categories.modelEvidence', { n: tr.length }) : t('analysis.validation.tr.none'),
    },
    {
      key: 'matlab',
      state: (compared.length ? 'done' : cases.length ? 'prepared' : 'none') as State,
      stateText: compared.length ? t('analysis.validation.categories.matlabCompared') : cases.length ? t('analysis.validation.categories.matlabPrepared') : t('analysis.validation.categories.matlabNone'),
      evidence: t('analysis.validation.categories.matlabEvidence', { n: cases.length, compared: compared.length }),
    },
    {
      key: 'field',
      state: (data.field_measurements && data.field_measurements !== 'none' ? 'done' : 'none') as State,
      stateText: data.field_measurements && data.field_measurements !== 'none' ? data.field_measurements : t('analysis.validation.categories.fieldNone'),
      evidence: t('analysis.validation.categories.fieldEvidence'),
    },
  ]
})
const stateIcon = (s: State) => (s === 'done' ? CircleCheck : s === 'none' ? CircleMinus : s === 'documented' ? FileText : CircleDashed)

// ------------------------------------------------------------------ TR 38.901
const folders = computed(() => v.value?.tr38901 ?? [])
watch(
  folders,
  (f) => {
    if (f.length && !f.some((x) => x.folder === store.trFolder)) store.trFolder = (f.find((x) => x.folder === v.value?.latest_tr38901) ?? f[0]!).folder
  },
  { immediate: true },
)
const folder = computed(() => folders.value.find((f) => f.folder === store.trFolder) ?? null)
const models = computed(() => [...new Set(folder.value?.bands.map((b) => b.model) ?? [])])
watch(
  models,
  (m) => {
    if (m.length && !m.includes(store.trModel ?? '')) store.trModel = m[0]!
  },
  { immediate: true },
)
const modelOptions = computed(() => models.value.map((m) => ({ value: m, label: m, ltr: true })))
const fArea = computed(() => (folder.value?.area ?? {}) as Record<string, unknown>)
const fProfile = computed(() => (folder.value?.profile ?? {}) as Record<string, unknown>)
const areaRole = computed(() => areas.data.value?.find((a) => a.name === fArea.value.name)?.role ?? null)
const areaRoleText = computed(() => {
  const r = areaRole.value
  if (r === 'study district' || r === 'provisional study area' || r === 'development fixture') return t(`analysis.roles.${r === 'study district' ? 'study' : r === 'provisional study area' ? 'provisional' : 'fixture'}`)
  return r ?? '—'
})
const rays = computed(() => (typeof fProfile.value.rays_per_site === 'number' ? fProfile.value.rays_per_site.toExponential(0).replace('+', '') : '—'))
const placeholderShare = computed(() => {
  const p = (fArea.value.height_categories_percent ?? null) as Record<string, number> | null
  return p && typeof p.placeholder === 'number' ? p.placeholder.toFixed(1) : null
})

const bandFreq = (id: string) => technologies.data.value?.find((x) => x.id === id)?.frequency_hz ?? null
const bandLabel = (id: string) => {
  const f = bandFreq(id)
  return f ? `${ghz(f)} GHz` : id
}
const sortedBands = (rows: ModelBand[]) => [...rows].sort((x, y) => (bandFreq(x.band) ?? 0) - (bandFreq(y.band) ?? 0))
const rows = computed(() => sortedBands(folder.value?.bands ?? []).sort((x, y) => x.model.localeCompare(y.model)))
const modelRows = computed(() => sortedBands((folder.value?.bands ?? []).filter((b) => b.model === store.trModel)))

const colorOf = (cls: 'los' | 'nlos') => {
  // LOS and NLOS take the two ends of the backend's diverging colormap (one palette for the project)
  const lut = presentation.data.value?.colormaps.diverging ?? []
  return (cls === 'los' ? lut[40] : lut[215]) ?? (cls === 'los' ? '#2a78d6' : '#e34948')
}
const rmseOption = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const r = modelRows.value
  const bar = (cls: 'los' | 'nlos', name: string) => ({
    type: 'bar' as const,
    name,
    barMaxWidth: 18,
    barGap: '20%',
    itemStyle: { color: colorOf(cls), borderRadius: [4, 4, 0, 0] },
    data: r.map((b) => (b[cls].rmse_db == null ? null : Number(b[cls].rmse_db.toFixed(2)))),
  })
  const sigma = (cls: 'los' | 'nlos') => r.map((b) => b[cls].sigma_sf_db ?? null)
  const line = (cls: 'los' | 'nlos') => ({
    type: 'line' as const,
    name: `${t('analysis.validation.tr.sigma')} ${t(`analysis.validation.tr.${cls}`)}`,
    data: sigma(cls),
    symbol: 'none',
    step: 'middle' as const,
    lineStyle: { type: 'dashed' as const, width: 1.5, color: colorOf(cls) },
    itemStyle: { color: colorOf(cls) },
  })
  return {
    grid: { left: 44, right: 16, top: 40, bottom: 32 },
    legend: { type: 'scroll' },
    xAxis: { type: 'category', data: r.map((b) => bandLabel(b.band)), axisTick: { show: false } },
    yAxis: { type: 'value', name: 'dB', min: 0, splitNumber: 4 },
    tooltip: tooltip(c, { trigger: 'axis', valueFormatter: (x: unknown) => (typeof x === 'number' ? `${x.toFixed(1)} dB` : '—') }),
    series: [bar('los', `${t('analysis.validation.tr.los')} RMSE`), bar('nlos', `${t('analysis.validation.tr.nlos')} RMSE`), line('los'), line('nlos')],
  }
})
const stat = (s: ErrorStats, k: 'mean_db' | 'rmse_db' | 'median_db') => (db(s[k]) ?? '—').replace('-', '−')

// ------------------------------------------------------------------ MATLAB and B1
const matlab = computed(() => v.value?.matlab ?? [])
const errorText = computed(() => (validation.error.value ? errorMessage(validation.error.value, t('common.offline')) : null))
</script>

<template>
  <Folio :kicker="t('analysis.validation.kicker')" :title="t('analysis.tabs.validation')" :description="t('analysis.validation.description')" :measure="1180" :aside="360" testid="analysis-validation">
    <StateBlock v-if="errorText" kind="error" :title="t('analysis.validation.failed')" :text="errorText">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="validation.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <StateBlock v-else-if="!v" kind="loading" :title="t('analysis.validation.loading')" />

    <template v-else>
      <!-- 1. the four categories, kept apart -->
      <AnSection id="val-cats" :title="t('analysis.validation.categories.title')">
        <div class="vt__scroll">
          <table class="at-table vt__cats" data-testid="validation-categories">
            <caption class="tw:sr-only">{{ t('analysis.validation.categories.title') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.validation.categories.category') }}</th>
                <th scope="col">{{ t('analysis.validation.categories.state') }}</th>
                <th scope="col">{{ t('analysis.validation.categories.evidence') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(c, i) in categories" :key="c.key" :data-category="c.key" :data-state="c.state">
                <th scope="row" class="vt__cat"><span class="vt__n num">{{ i + 1 }}</span>{{ t(`analysis.validation.categories.${c.key}`) }}</th>
                <td>
                  <span class="vt__state" :class="`vt__state--${c.state}`">
                    <component :is="stateIcon(c.state)" :size="15" aria-hidden="true" />{{ c.stateText }}
                  </span>
                </td>
                <td class="vt__evidence">{{ c.evidence }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <template #notes><p>{{ t('analysis.validation.scope.text') }}</p></template>
      </AnSection>

      <!-- 2. TR 38.901 model-to-model -->
      <AnSection id="val-tr" :title="t('analysis.validation.tr.title')">
        <template v-if="folders.length > 1" #actions>
          <ToolbarSelect
            v-model="store.trFolder"
            :options="folders.map((f) => ({ value: f.folder, title: stamp(f.created_utc), subtitle: f.folder, ltr: true }))"
            :label="t('analysis.validation.tr.folder')"
            max-width="18rem"
          />
        </template>
        <StateBlock v-if="!folder" kind="empty" :title="t('analysis.validation.tr.none')" compact plain />
        <template v-else>
          <p class="at-callout at-callout--warn" role="note">
            {{ areaRole === 'study district' ? t('analysis.validation.tr.datasetStudy', { profile: String(fProfile.name ?? '—') }) : t('analysis.validation.tr.datasetOther', { role: areaRoleText, profile: String(fProfile.name ?? '—') }) }}
            <bdi dir="ltr">{{ fArea.name }} / {{ fArea.variant }}</bdi>
            <template v-if="placeholderShare"> · {{ t('analysis.validation.tr.placeholder', { pct: placeholderShare }) }}</template>
          </p>
          <dl class="vt__facts">
            <div><dt>{{ t('analysis.validation.tr.profile') }}</dt><dd><bdi dir="ltr" class="num">{{ fProfile.name }} · {{ fProfile.cell_size_m }} m · {{ rays }}</bdi> <span class="vt__quiet">({{ fProfile.status }})</span></dd></div>
            <div><dt>{{ t('analysis.validation.tr.created') }}</dt><dd><bdi dir="ltr" class="num">{{ stamp(folder.created_utc) }} UTC</bdi></dd></div>
            <div><dt>{{ t('analysis.validation.tr.category') }}</dt><dd><bdi dir="ltr" lang="en">{{ folder.category ?? '—' }}</bdi></dd></div>
            <div v-for="m in models" :key="m">
              <dt><bdi dir="ltr">{{ m }}</bdi></dt>
              <dd>
                {{ t('analysis.validation.tr.bsHeight') }} <bdi dir="ltr" class="num">{{ folder.bs_position_m[m]?.[2] ?? '—' }} m</bdi>
                · {{ t('analysis.validation.tr.losShare') }} <bdi dir="ltr" class="num">{{ folder.los_share[m] == null ? '—' : `${(folder.los_share[m]! * 100).toFixed(0)} %` }}</bdi>
              </dd>
            </div>
          </dl>

          <div class="vt__scroll">
            <table class="at-table at-table--compact vt__tr">
              <caption class="tw:sr-only">{{ t('analysis.validation.tr.title') }}</caption>
              <thead>
                <tr>
                  <th rowspan="2" scope="col">{{ t('analysis.validation.tr.model') }}</th>
                  <th rowspan="2" scope="col">{{ t('analysis.validation.tr.band') }}</th>
                  <th rowspan="2" scope="col" class="num">{{ t('analysis.validation.tr.cells') }}</th>
                  <th colspan="3" scope="colgroup" class="vt__grp">{{ t('analysis.validation.tr.los') }} <span class="vt__unit">dB</span></th>
                  <th colspan="3" scope="colgroup" class="vt__grp">{{ t('analysis.validation.tr.nlos') }} <span class="vt__unit">dB</span></th>
                  <th colspan="2" scope="colgroup" class="vt__grp">{{ t('analysis.validation.tr.all') }} <span class="vt__unit">dB</span></th>
                </tr>
                <tr>
                  <th scope="col" class="num vt__sub">n</th>
                  <th scope="col" class="num vt__sub">{{ t('analysis.validation.tr.mean') }}</th>
                  <th scope="col" class="num vt__sub">RMSE</th>
                  <th scope="col" class="num vt__sub">n</th>
                  <th scope="col" class="num vt__sub">{{ t('analysis.validation.tr.mean') }}</th>
                  <th scope="col" class="num vt__sub">RMSE</th>
                  <th scope="col" class="num vt__sub">{{ t('analysis.validation.tr.mean') }}</th>
                  <th scope="col" class="num vt__sub">RMSE</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in rows" :key="`${r.model}-${r.band}`" :class="{ on: r.model === store.trModel }">
                  <td><bdi dir="ltr" class="vt__strong">{{ r.model }}</bdi></td>
                  <td><bdi dir="ltr" class="num">{{ bandLabel(r.band) }}</bdi> <bdi dir="ltr" class="vt__quiet vt__small">{{ r.band }}</bdi></td>
                  <td class="num">{{ r.cells ?? '—' }}</td>
                  <td class="num vt__quiet vt__grp-start">{{ r.los.n ?? '—' }}</td>
                  <td class="num"><bdi dir="ltr">{{ stat(r.los, 'mean_db') }}</bdi></td>
                  <td class="num vt__strong"><bdi dir="ltr">{{ stat(r.los, 'rmse_db') }}</bdi></td>
                  <td class="num vt__quiet vt__grp-start">{{ r.nlos.n ?? '—' }}</td>
                  <td class="num"><bdi dir="ltr">{{ stat(r.nlos, 'mean_db') }}</bdi></td>
                  <td class="num vt__strong"><bdi dir="ltr">{{ stat(r.nlos, 'rmse_db') }}</bdi></td>
                  <td class="num vt__grp-start"><bdi dir="ltr">{{ stat(r.all, 'mean_db') }}</bdi></td>
                  <td class="num"><bdi dir="ltr">{{ stat(r.all, 'rmse_db') }}</bdi></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="at-note">{{ t('analysis.validation.tr.meanNote') }}</p>

          <figure class="vt__fig">
            <div class="vt__fig-head">
              <figcaption class="vt__cap">{{ t('analysis.validation.tr.rmseChart', { model: store.trModel ?? '' }) }}</figcaption>
              <Segmented v-if="models.length" :model-value="store.trModel ?? ''" :options="modelOptions" :label="t('analysis.validation.tr.model')" size="sm" testid="tr-model" @update:model-value="(m) => (store.trModel = m)" />
            </div>
            <Chart :option="rmseOption" height="240px" :export-name="`tr38901-rmse-${store.trModel}`" :label="t('analysis.validation.tr.rmseChart', { model: store.trModel ?? '' })" />
          </figure>
          <ValidationPathLoss :folder="folder.folder" :band-label="bandLabel" />

          <div class="vt__reasons">
            <h4 class="vt__h">{{ t('analysis.validation.tr.reasons') }}</h4>
            <dl class="vt__facts vt__facts--stack">
              <div v-for="m in models" :key="m">
                <dt><bdi dir="ltr">{{ m }}</bdi></dt>
                <dd v-if="!folder.applicability_reasons[m]?.length" class="vt__quiet">{{ t('analysis.validation.tr.noReasons') }}</dd>
                <dd v-else><bdi dir="ltr" lang="en">{{ folder.applicability_reasons[m]!.join('; ') }}</bdi></dd>
              </div>
            </dl>
          </div>
        </template>
      </AnSection>

      <ValidationRecords />
      <ValidationScopes />
    </template>

    <template #aside>
      <div v-if="v" class="vt__aside">
        <AnSection id="val-b1" :title="t('analysis.validation.b1.title')" dense>
          <dl class="at-rows vt__b1">
            <div><dt>{{ t('analysis.validation.b1.tolerance') }}</dt><dd><bdi dir="ltr" class="num">{{ v.b1.los_median_abs_tolerance_db == null ? '—' : `± ${v.b1.los_median_abs_tolerance_db} dB` }}</bdi></dd></div>
            <div><dt>{{ t('analysis.validation.b1.status') }}</dt><dd><bdi dir="ltr" lang="en">{{ v.b1.status ?? '—' }}</bdi></dd></div>
            <div><dt>{{ t('analysis.validation.b1.approvedOn') }}</dt><dd><bdi dir="ltr" class="num">{{ v.b1.approved_on.join(', ') || '—' }}</bdi></dd></div>
            <div><dt>{{ t('analysis.validation.b1.source') }}</dt><dd><bdi dir="ltr" class="vt__small">{{ v.b1.source }}</bdi></dd></div>
          </dl>
          <div class="vt__decision">
            <p class="at-eyebrow">{{ t('analysis.validation.b1.decision') }}</p>
            <p class="vt__decision-text"><bdi dir="ltr" lang="en">{{ v.b1.decision }}</bdi></p>
          </div>
          <p class="at-callout">{{ t('analysis.validation.b1.applies') }}</p>
        </AnSection>
        <AnSection id="val-matlab" :title="t('analysis.validation.matlab.title')" dense>
          <MatlabCases :cases="matlab" :folders="folders" @recorded="validation.refetch()" />
        </AnSection>
      </div>
      <StateBlock v-else-if="!errorText" kind="loading" :title="t('analysis.validation.loading')" compact plain class="vt__aside-state" />
    </template>
  </Folio>
</template>

<style scoped>
.vt__scroll {
  overflow-x: auto;
}
.vt__cats th,
.vt__cats td {
  vertical-align: top;
}
.vt__cat {
  position: static;
  inline-size: 16rem;
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: normal;
  color: rgb(var(--v-theme-ink));
  background: transparent;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.vt__n {
  display: inline-block;
  min-inline-size: 1rem;
  margin-inline-end: 8px;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.vt__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  white-space: nowrap;
}
.vt__state--done {
  color: rgb(var(--v-theme-success));
}
.vt__state--prepared {
  color: rgb(var(--v-theme-warning));
}
.vt__state--documented {
  color: rgb(var(--v-theme-info));
}
.vt__state--none {
  color: rgb(var(--v-theme-ink-3));
}
.vt__evidence {
  min-inline-size: 18rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
}
.vt__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 28px;
}
.vt__facts > div {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.vt__facts dt {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.vt__facts dd {
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.vt__facts--stack {
  flex-direction: column;
  gap: 8px;
}
.vt__facts--stack dd {
  font-weight: 400;
  color: rgb(var(--v-theme-ink-2));
}
.vt__tr th,
.vt__tr td {
  white-space: nowrap;
}
.vt__grp {
  text-align: center;
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.vt__grp-start {
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.vt__sub {
  position: sticky;
  inset-block-start: 33px;
}
.vt__unit {
  font-weight: 500;
}
.vt__strong {
  font-weight: 600;
}
.vt__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.vt__small {
  font-size: 0.75rem;
}
.vt__fig {
  display: grid;
  gap: 4px;
  margin: 0;
}
.vt__fig-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.vt__cap {
  font-size: 0.8125rem;
  font-weight: 600;
}
.vt__reasons {
  display: grid;
  gap: 6px;
}
.vt__h {
  font-size: 0.8125rem;
  font-weight: 600;
}
.vt__aside {
  display: grid;
}
.vt__aside-state {
  margin: 16px;
}
.vt__b1 > div {
  grid-template-columns: minmax(110px, 46%) minmax(0, 1fr);
}
.vt__decision {
  display: grid;
  gap: 2px;
}
.vt__decision-text {
  font-size: 0.8125rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
}
</style>
