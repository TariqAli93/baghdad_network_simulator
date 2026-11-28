<script setup lang="ts">
/**
 * Analysis › Scientific validation. Four categories kept apart: analytical verification, model-to-model
 * (ray tracing vs 3GPP TR 38.901), the MATLAB cross-check (prepared, not executed until a comparison exists) and
 * field measurements (none). States come from /validation; a result is never called validated here.
 */
import { CircleCheck, CircleDashed, CircleMinus, Download, FileUp } from '@lucide/vue'
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetValidation } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { ErrorStats, ModelBand } from '@/api/generated/model'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { useListTechnologies } from '@/api/generated/catalog/catalog'
import { ApiError } from '@/api/http'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { db, ghz, stamp } from '@/features/analysis/runs'
import { useAnalysisStore } from '@/features/analysis/store'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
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
const stateIcon = (s: State) => (s === 'done' ? CircleCheck : s === 'none' ? CircleMinus : CircleDashed)
const stateTone = (s: State) => (s === 'done' ? 'tw:text-ok' : s === 'prepared' ? 'tw:text-warn' : s === 'documented' ? 'tw:text-note' : 'tw:text-ink-3')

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
  const p = presentation.data.value
  // LOS and NLOS take the two ends of the backend's diverging colormap (one palette for the project)
  const lut = p?.colormaps.diverging ?? []
  return (cls === 'los' ? lut[40] : lut[215]) ?? (cls === 'los' ? '#2a78d6' : '#e34948')
}
const rmseOption = computed<ChartOption>(() => {
  const r = modelRows.value
  const bar = (cls: 'los' | 'nlos', name: string) => ({
    type: 'bar' as const,
    name,
    barMaxWidth: 18,
    itemStyle: { color: colorOf(cls) },
    data: r.map((b) => (b[cls].rmse_db == null ? null : Number(b[cls].rmse_db.toFixed(2)))),
  })
  const sigma = (cls: 'los' | 'nlos') => r.map((b) => b[cls].sigma_sf_db ?? null)
  return {
    grid: { left: 40, right: 16, top: 36, bottom: 30 },
    xAxis: { type: 'category', data: r.map((b) => bandLabel(b.band)), axisTick: { show: false } },
    yAxis: { type: 'value', name: 'dB', min: 0, splitNumber: 4 },
    tooltip: { trigger: 'axis', valueFormatter: (x) => (typeof x === 'number' ? `${x.toFixed(1)} dB` : '—') },
    series: [
      bar('los', `${t('analysis.validation.tr.los')} RMSE`),
      bar('nlos', `${t('analysis.validation.tr.nlos')} RMSE`),
      {
        type: 'line' as const,
        name: `${t('analysis.validation.tr.sigma')} ${t('analysis.validation.tr.los')}`,
        data: sigma('los'),
        symbol: 'none',
        step: 'middle' as const,
        lineStyle: { type: 'dashed' as const, width: 1.2, color: colorOf('los') },
        itemStyle: { color: colorOf('los') },
      },
      {
        type: 'line' as const,
        name: `${t('analysis.validation.tr.sigma')} ${t('analysis.validation.tr.nlos')}`,
        data: sigma('nlos'),
        symbol: 'none',
        step: 'middle' as const,
        lineStyle: { type: 'dashed' as const, width: 1.2, color: colorOf('nlos') },
        itemStyle: { color: colorOf('nlos') },
      },
    ],
  }
})
const stat = (s: ErrorStats, k: 'mean_db' | 'rmse_db' | 'median_db') => db(s[k])

// ------------------------------------------------------------------ MATLAB and B1
const matlab = computed(() => v.value?.matlab ?? [])
const receivers = (r: Record<string, unknown> | null) => (r ?? {}) as { count?: number; height_m?: number; antenna?: string; selection?: string }
const errorText = computed(() => {
  const e = validation.error.value
  if (!e) return null
  return e instanceof ApiError && e.offline ? t('common.offline') : String((e as Error).message ?? e)
})
</script>

<template>
  <div class="tw:h-full tw:overflow-auto tw:bg-surface">
    <div v-if="errorText" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
      <span class="tw:text-bad">{{ t('analysis.loadFailed', { message: errorText }) }}</span>
      <v-btn size="small" variant="outlined" @click="validation.refetch()">{{ t('common.retry') }}</v-btn>
    </div>
    <p v-else-if="!v" class="tw:p-6 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>

    <template v-else>
      <!-- 1. categories -->
      <section class="tw:border-b tw:border-line" aria-labelledby="val-cats">
        <h2 id="val-cats" class="an-sect">{{ t('analysis.validation.categories.title') }}</h2>
        <table class="an-table">
          <thead>
            <tr>
              <th class="tw:w-[18rem]">{{ t('analysis.validation.categories.category') }}</th>
              <th class="tw:w-[14rem]">{{ t('analysis.validation.categories.state') }}</th>
              <th>{{ t('analysis.validation.categories.evidence') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(c, i) in categories" :key="c.key">
              <td class="tw:font-medium"><span class="num tw:me-1.5 tw:text-ink-3">{{ i + 1 }}</span>{{ t(`analysis.validation.categories.${c.key}`) }}</td>
              <td>
                <span class="tw:inline-flex tw:items-center tw:gap-1.5" :class="stateTone(c.state)">
                  <component :is="stateIcon(c.state)" :size="14" aria-hidden="true" />{{ c.stateText }}
                </span>
              </td>
              <td class="tw:whitespace-normal tw:text-ink-2">{{ c.evidence }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <div class="val-grid">
        <!-- 2. TR 38.901 -->
        <section class="tw:min-w-0 tw:border-b tw:border-line" aria-labelledby="val-tr">
          <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1 tw:pe-4">
            <h2 id="val-tr" class="an-sect">{{ t('analysis.validation.tr.title') }}</h2>
            <ToolbarSelect
              v-if="folders.length > 1"
              v-model="store.trFolder"
              :options="folders.map((f) => ({ value: f.folder, title: stamp(f.created_utc), subtitle: f.folder, ltr: true }))"
              :label="t('analysis.validation.tr.folder')"
              max-width="16rem"
            />
          </div>
          <p v-if="!folder" class="tw:px-4 tw:pb-4 tw:text-xs tw:text-ink-3">{{ t('analysis.validation.tr.none') }}</p>
          <template v-else>
            <p class="tw:mx-4 tw:mb-2 tw:rounded-control tw:border tw:border-warn/40 tw:bg-warn/5 tw:px-3 tw:py-2 tw:text-xs tw:text-ink" role="note">
              {{ areaRole === 'study district' ? t('analysis.validation.tr.datasetStudy', { profile: String(fProfile.name ?? '—') }) : t('analysis.validation.tr.datasetOther', { role: areaRoleText, profile: String(fProfile.name ?? '—') }) }}
              <bdi dir="ltr" class="mono">{{ fArea.name }} / {{ fArea.variant }}</bdi>
              <template v-if="placeholderShare"> · {{ t('analysis.validation.tr.placeholder', { pct: placeholderShare }) }}</template>
            </p>
            <dl class="an-facts tw:flex tw:flex-wrap tw:gap-x-5 tw:gap-y-1 tw:px-4 tw:pb-2 tw:text-xs">
              <div class="tw:flex tw:gap-1.5"><dt class="tw:text-ink-3">{{ t('analysis.validation.tr.profile') }}</dt><dd><bdi dir="ltr" class="num">{{ fProfile.name }} · {{ fProfile.cell_size_m }} m · {{ rays }}</bdi> <span class="tw:text-ink-3">({{ fProfile.status }})</span></dd></div>
              <div class="tw:flex tw:gap-1.5"><dt class="tw:text-ink-3">{{ t('analysis.validation.tr.created') }}</dt><dd><bdi dir="ltr" class="num">{{ stamp(folder.created_utc) }} UTC</bdi></dd></div>
              <div class="tw:flex tw:gap-1.5"><dt class="tw:text-ink-3">{{ t('analysis.validation.tr.category') }}</dt><dd><bdi dir="ltr" lang="en">{{ folder.category ?? '—' }}</bdi></dd></div>
              <div v-for="m in models" :key="m" class="tw:flex tw:gap-1.5">
                <dt class="tw:text-ink-3"><bdi dir="ltr">{{ m }}</bdi></dt>
                <dd>
                  <span class="tw:text-ink-3">{{ t('analysis.validation.tr.bsHeight') }}</span>
                  <Qty class="tw:ms-1" :value="folder.bs_position_m[m]?.[2] ?? null" unit="m" />
                  · <span class="tw:text-ink-3">{{ t('analysis.validation.tr.losShare') }}</span>
                  <Qty class="tw:ms-1" :value="folder.los_share[m] == null ? null : (folder.los_share[m]! * 100).toFixed(0)" unit="%" />
                </dd>
              </div>
            </dl>

            <div class="tw:overflow-x-auto">
              <table class="an-table">
                <thead>
                  <tr>
                    <th rowspan="2">{{ t('analysis.validation.tr.model') }}</th>
                    <th rowspan="2">{{ t('analysis.validation.tr.band') }}</th>
                    <th rowspan="2" class="an-num">{{ t('analysis.validation.tr.cells') }}</th>
                    <th colspan="3" class="grp">{{ t('analysis.validation.tr.los') }}</th>
                    <th colspan="3" class="grp">{{ t('analysis.validation.tr.nlos') }}</th>
                    <th colspan="2" class="grp">{{ t('analysis.validation.tr.all') }}</th>
                  </tr>
                  <tr>
                    <th class="an-num">n</th>
                    <th class="an-num">{{ t('analysis.validation.tr.mean') }}</th>
                    <th class="an-num">RMSE</th>
                    <th class="an-num">n</th>
                    <th class="an-num">{{ t('analysis.validation.tr.mean') }}</th>
                    <th class="an-num">RMSE</th>
                    <th class="an-num">{{ t('analysis.validation.tr.mean') }}</th>
                    <th class="an-num">RMSE</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in rows" :key="`${r.model}-${r.band}`" :class="{ 'row--on': r.model === store.trModel }">
                    <td><bdi dir="ltr" class="tw:font-medium">{{ r.model }}</bdi></td>
                    <td><Qty :value="bandLabel(r.band)" /> <bdi dir="ltr" class="mono tw:text-2xs tw:text-ink-3">{{ r.band }}</bdi></td>
                    <td class="an-num num">{{ r.cells ?? '—' }}</td>
                    <td class="an-num num tw:text-ink-2">{{ r.los.n ?? '—' }}</td>
                    <td class="an-num"><Qty :value="stat(r.los, 'mean_db')" unit="dB" /></td>
                    <td class="an-num tw:font-semibold"><Qty :value="stat(r.los, 'rmse_db')" unit="dB" /></td>
                    <td class="an-num num tw:text-ink-2">{{ r.nlos.n ?? '—' }}</td>
                    <td class="an-num"><Qty :value="stat(r.nlos, 'mean_db')" unit="dB" /></td>
                    <td class="an-num tw:font-semibold"><Qty :value="stat(r.nlos, 'rmse_db')" unit="dB" /></td>
                    <td class="an-num"><Qty :value="stat(r.all, 'mean_db')" unit="dB" /></td>
                    <td class="an-num"><Qty :value="stat(r.all, 'rmse_db')" unit="dB" /></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="tw:px-4 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.tr.meanNote') }}</p>

            <figure class="tw:m-0 tw:border-t tw:border-line">
              <div class="tw:flex tw:flex-wrap tw:items-center tw:justify-between tw:gap-2 tw:pe-4">
                <figcaption class="an-sect">{{ t('analysis.validation.tr.rmseChart', { model: store.trModel ?? '' }) }}</figcaption>
                <v-btn-toggle v-model="store.trModel" mandatory density="compact" :aria-label="t('analysis.validation.tr.model')">
                  <v-btn v-for="m in models" :key="m" :value="m" height="26" class="tw:text-xs">{{ m }}</v-btn>
                </v-btn-toggle>
              </div>
              <Chart :option="rmseOption" height="240px" :export-name="`tr38901-rmse-${store.trModel}`" />
            </figure>

            <div class="tw:border-t tw:border-line tw:pb-3">
              <h3 class="an-sect">{{ t('analysis.validation.tr.reasons') }}</h3>
              <ul class="tw:list-none tw:grid tw:gap-1 tw:px-4 tw:text-xs">
                <li v-for="m in models" :key="m" class="tw:flex tw:gap-2">
                  <bdi dir="ltr" class="tw:w-12 tw:shrink-0 tw:font-medium">{{ m }}</bdi>
                  <span v-if="!folder.applicability_reasons[m]?.length" class="tw:text-ink-3">{{ t('analysis.validation.tr.noReasons') }}</span>
                  <bdi v-else dir="ltr" lang="en" class="tw:text-ink-2">{{ folder.applicability_reasons[m]!.join('; ') }}</bdi>
                </li>
              </ul>
            </div>
          </template>
        </section>

        <!-- aside: B1, MATLAB, scope -->
        <aside class="val-aside tw:min-w-0 tw:border-b tw:border-line">
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="val-b1">
            <h2 id="val-b1" class="an-sect">{{ t('analysis.validation.b1.title') }}</h2>
            <dl class="an-kv tw:px-4">
              <dt>{{ t('analysis.validation.b1.tolerance') }}</dt>
              <dd><Qty :value="v.b1.los_median_abs_tolerance_db" unit="dB" /></dd>
              <dt>{{ t('analysis.validation.b1.status') }}</dt>
              <dd><bdi dir="ltr" lang="en">{{ v.b1.status ?? '—' }}</bdi></dd>
              <dt>{{ t('analysis.validation.b1.approvedOn') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ v.b1.approved_on.join(', ') || '—' }}</bdi></dd>
              <dt>{{ t('analysis.validation.b1.source') }}</dt>
              <dd><bdi dir="ltr" class="mono tw:text-2xs">{{ v.b1.source }}</bdi></dd>
            </dl>
            <div class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.b1.decision') }}</div>
            <p class="tw:px-4 tw:pt-0.5 tw:text-xs tw:text-ink-2"><bdi dir="ltr" lang="en">{{ v.b1.decision }}</bdi></p>
            <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.b1.applies') }}</p>
          </section>

          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="val-matlab">
            <div class="tw:flex tw:items-center tw:justify-between tw:gap-2 tw:pe-3">
              <h2 id="val-matlab" class="an-sect">{{ t('analysis.validation.matlab.title') }}</h2>
              <div class="tw:flex tw:gap-1">
                <v-tooltip :text="t('common.comingInPhase', { phase: 4 })" location="bottom">
                  <template #activator="{ props: tip }">
                    <span v-bind="tip"><v-btn size="small" variant="outlined" disabled :prepend-icon="Download">{{ t('analysis.validation.matlab.export') }}</v-btn></span>
                  </template>
                </v-tooltip>
                <v-tooltip :text="t('common.comingInPhase', { phase: 4 })" location="bottom">
                  <template #activator="{ props: tip }">
                    <span v-bind="tip"><v-btn size="small" variant="outlined" disabled :prepend-icon="FileUp">{{ t('analysis.validation.matlab.import') }}</v-btn></span>
                  </template>
                </v-tooltip>
              </div>
            </div>
            <p v-if="!matlab.length" class="tw:px-4 tw:text-xs tw:text-ink-3">{{ t('analysis.validation.matlab.none') }}</p>
            <article v-for="c in matlab" :key="c.folder" class="tw:mx-4 tw:mt-1 tw:grid tw:gap-2 tw:border-t tw:border-line tw:pt-2 tw:text-xs">
              <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
                <bdi dir="ltr" class="mono tw:font-medium">{{ c.case }}</bdi>
                <span class="an-tag" :class="c.status === 'compared' ? (c.meets_b1 ? 'an-tag--ok' : 'an-tag--bad') : 'an-tag--warn'">
                  {{ c.status === 'compared' ? t('analysis.validation.categories.matlabCompared') : t('analysis.validation.categories.matlabPrepared') }}
                </span>
              </div>
              <dl class="an-kv">
                <dt>{{ t('analysis.validation.matlab.bands') }}</dt>
                <dd><Qty v-for="f in c.frequencies_hz" :key="f" class="tw:me-2" :value="ghz(f)" unit="GHz" /></dd>
                <dt>{{ t('analysis.validation.matlab.receivers') }}</dt>
                <dd>
                  <span class="num">{{ receivers(c.receivers).count ?? '—' }}</span>
                  · <Qty :value="receivers(c.receivers).height_m ?? null" unit="m" />
                  · <bdi dir="ltr" lang="en">{{ receivers(c.receivers).antenna ?? '—' }}</bdi>
                  <div class="tw:text-2xs tw:text-ink-3"><bdi dir="ltr" lang="en">{{ receivers(c.receivers).selection }}</bdi></div>
                </dd>
                <dt>{{ t('analysis.validation.matlab.source') }}</dt>
                <dd><bdi dir="ltr" class="mono tw:text-2xs">{{ c.source_run ?? '—' }}</bdi></dd>
                <dt>{{ t('analysis.validation.matlab.folder') }}</dt>
                <dd><bdi dir="ltr" class="mono tw:text-2xs">{{ c.folder }}</bdi></dd>
                <dt>{{ t('analysis.validation.matlab.meets') }}</dt>
                <dd :class="c.meets_b1 == null ? 'tw:text-ink-3' : c.meets_b1 ? 'tw:text-ok' : 'tw:text-bad'">
                  {{ c.meets_b1 == null ? t('analysis.validation.matlab.notEvaluated') : c.meets_b1 ? t('common.yes') : t('common.no') }}
                </dd>
              </dl>
              <p v-if="c.status !== 'compared'" class="tw:text-2xs tw:text-warn">{{ t('analysis.validation.matlab.noComparison') }}</p>
            </article>
          </section>

          <section class="tw:pb-4" aria-labelledby="val-scope">
            <h2 id="val-scope" class="an-sect">{{ t('analysis.validation.scope.title') }}</h2>
            <p class="tw:px-4 tw:text-xs tw:leading-relaxed tw:text-ink-2">{{ t('analysis.validation.scope.text') }}</p>
          </section>
        </aside>
      </div>
    </template>
  </div>
</template>

<style scoped>
.val-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
@media (min-width: 1200px) {
  .val-grid {
    grid-template-columns: minmax(0, 1fr) 24rem;
  }
  .val-aside {
    border-inline-start: 1px solid rgb(var(--v-theme-border));
  }
}
.grp {
  text-align: center;
  border-inline-start: 1px solid rgb(var(--v-theme-border));
}
.row--on {
  background: rgb(var(--v-theme-primary) / 0.05);
}
</style>
