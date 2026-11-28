<script setup lang="ts">
/**
 * Comparison › recorded analyses (legacy Comparison page tabs "3GPP model check", "Sensitivity Analysis",
 * "Limitations"): the TR 38.901 RMSE of the latest comparison (model-to-model, category 2), the threshold × load
 * sensitivity sweeps of scripts/run_sensitivity.py (coverage vs SINR threshold at one load, all sites and site 1 alone;
 * the reference threshold is the record's sourced value), the height-model comparisons of
 * scripts/run_height_sensitivity.py (their own path-loss criterion, illustrative), and the general limitations.
 */
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetHeightSensitivity, useGetLimitations, useGetSensitivity, useGetValidation } from '@/api/generated/analysis/analysis'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import { curvePoints, curvesAt, rmseSeries, type CurvesAtLoad, type RmseRow } from '@/features/analysis/recorded'
import { ghz } from '@/features/analysis/runs'
import { useAnalysisStore } from '@/features/analysis/store'
import { useUiStore } from '@/stores/ui'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const theme = useTheme()
const ui = useUiStore()
const store = useAnalysisStore()
const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }
const validation = useGetValidation({ query: { staleTime: 60_000 } })
const sensitivity = useGetSensitivity({ query: { staleTime: 60_000 } })
const heights = useGetHeightSensitivity({ query: { staleTime: 60_000 } })
const limits = useGetLimitations({ query: FOREVER })
const presentation = useGetPresentation({ query: FOREVER })
const technologies = useListTechnologies({ query: FOREVER })
const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const freq = (id: string) => technologies.data.value?.find((x) => x.id === id)?.frequency_hz ?? null
const bandLabel = (id: string) => (freq(id) ? `${ghz(freq(id)!)} GHz` : id)

// ------------------------------------------------------------------ TR 38.901 RMSE (recorded)
const rows = computed(() => (validation.data.value?.rows ?? []) as unknown as RmseRow[])
const bands = computed(() => [...new Set(rows.value.map((r) => r.scenario_id))].sort((a, b) => (freq(a) ?? 0) - (freq(b) ?? 0)))
const rmseOption = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const lut = presentation.data.value?.colormaps.diverging ?? []
  const tone = { LOS: lut[40] ?? c.primary, NLOS: lut[215] ?? c.error }
  const series = (['UMa', 'UMi'] as const).flatMap((model) =>
    (['LOS', 'NLOS'] as const).map((cls) => ({
      type: 'line' as const,
      name: `${model} ${cls}`,
      data: rmseSeries(rows.value, model, cls, bands.value),
      symbol: cls === 'LOS' ? 'circle' : 'rect',
      lineStyle: { type: model === 'UMa' ? ('solid' as const) : ('dashed' as const), color: tone[cls] },
      itemStyle: { color: tone[cls] },
    })),
  )
  return {
    grid: { left: 40, right: 16, top: 40, bottom: 30 },
    legend: { top: 0 },
    xAxis: { type: 'category', data: bands.value.map(bandLabel), axisTick: { show: false } },
    yAxis: { type: 'value', name: 'dB', min: 0 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} dB` : '—') },
    series,
  }
})

// ------------------------------------------------------------------ threshold × load sensitivity (recorded)
const analysis = computed(() => sensitivity.data.value?.analyses[0] ?? null)
const loads = computed(() => ((analysis.value?.loads ?? []) as number[]))
watch(
  loads,
  (l) => {
    if (l.length && !l.includes(store.sensLoad ?? Number.NaN)) store.sensLoad = l[0]!
  },
  { immediate: true },
)
const curves = computed(() => curvesAt(((analysis.value?.curves ?? []) as unknown as CurvesAtLoad[]), store.sensLoad))
const labels = computed(() => ((analysis.value?.labels ?? {}) as Record<string, string>))
const sensOption = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const cv = curves.value
  if (!cv) return {}
  const refs = cv.reference_thresholds_db
  return {
    grid: { left: 44, right: 16, top: 48, bottom: 34 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'value', name: t('analysis.recorded.sens.thresholdAxis'), nameLocation: 'middle', nameGap: 20 },
    yAxis: { type: 'value', name: '%', min: 0, max: 100 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) },
    series: cv.scenarios.flatMap((s, i) => [
      {
        type: 'line' as const,
        name: `${labels.value[s.scenario] ?? s.scenario} — ${t('analysis.recorded.sens.allSites')}`,
        data: curvePoints(s, 'all'),
        lineStyle: { color: colors.value[s.scenario] ?? c.primary, width: 1.8 },
        itemStyle: { color: colors.value[s.scenario] ?? c.primary },
        markLine:
          i === 0 && refs.length
            ? { silent: true, symbol: 'none', lineStyle: { type: 'dashed' as const, color: c['ink-2'] }, label: { formatter: `${t('analysis.recorded.sens.reference')} {c} dB`, fontSize: 10 }, data: refs.map((x) => ({ xAxis: x })) }
            : undefined,
      },
      {
        type: 'line' as const,
        name: `${labels.value[s.scenario] ?? s.scenario} — ${t('analysis.recorded.sens.site1')}`,
        data: curvePoints(s, 'site1'),
        showSymbol: false,
        lineStyle: { color: colors.value[s.scenario] ?? c.primary, width: 1, type: 'dotted' as const },
        itemStyle: { color: colors.value[s.scenario] ?? c.primary },
      },
    ]),
  }
})

const pct = (v: unknown, d = 1) => (typeof v === 'number' ? (v * 100).toFixed(d) : null)
const heightRows = computed(() => heights.data.value?.analyses ?? [])
</script>

<template>
  <div class="tw:h-full tw:overflow-auto tw:bg-surface" data-testid="recorded-analyses">
    <!-- TR 38.901 RMSE -->
    <section class="tw:border-b tw:border-line" aria-labelledby="ra-tr">
      <h2 id="ra-tr" class="an-sect">{{ t('analysis.recorded.tr.title') }}</h2>
      <p v-if="!rows.length" class="tw:px-4 tw:pb-3 tw:text-xs tw:text-ink-3">{{ t('analysis.validation.tr.none') }}</p>
      <template v-else>
        <p class="tw:px-4 tw:text-2xs tw:text-ink-3">{{ t('analysis.recorded.tr.caption', { folder: validation.data.value?.latest_tr38901 ?? '—' }) }}</p>
        <Chart :option="rmseOption" height="260px" export-name="tr38901-rmse" />
        <div class="tw:overflow-x-auto tw:pb-3">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('analysis.validation.tr.model') }}</th>
                <th>{{ t('analysis.validation.tr.band') }}</th>
                <th>{{ t('analysis.recorded.tr.class') }}</th>
                <th class="an-num">n</th>
                <th class="an-num">{{ t('analysis.validation.tr.mean') }}</th>
                <th class="an-num">σ</th>
                <th class="an-num">RMSE</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in validation.data.value?.rows ?? []" :key="i">
                <td><bdi dir="ltr">{{ r.model }}</bdi></td>
                <td>{{ bandLabel(String(r.scenario_id)) }}</td>
                <td><bdi dir="ltr">{{ r.class }}</bdi></td>
                <td class="an-num num">{{ r.n }}</td>
                <td class="an-num"><Qty :value="typeof r.mean_error_db === 'number' ? r.mean_error_db.toFixed(1) : null" unit="dB" /></td>
                <td class="an-num"><Qty :value="typeof r.std_db === 'number' ? r.std_db.toFixed(1) : null" unit="dB" /></td>
                <td class="an-num tw:font-semibold"><Qty :value="typeof r.rmse_db === 'number' ? r.rmse_db.toFixed(1) : null" unit="dB" /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </section>

    <!-- threshold × load sensitivity -->
    <section class="tw:border-b tw:border-line" aria-labelledby="ra-sens" data-testid="recorded-sensitivity">
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-3 tw:pe-4">
        <h2 id="ra-sens" class="an-sect">{{ t('analysis.recorded.sens.title') }}</h2>
        <v-btn-toggle v-if="loads.length > 1" v-model="store.sensLoad" mandatory density="compact" :aria-label="t('analysis.recorded.sens.load')">
          <v-btn v-for="l in loads" :key="l" :value="l" height="26" class="tw:text-xs">{{ t('analysis.recorded.sens.loadN', { load: l }) }}</v-btn>
        </v-btn-toggle>
      </div>
      <p v-if="!analysis" class="tw:px-4 tw:pb-3 tw:text-xs tw:text-ink-3" data-testid="recorded-sensitivity-none">{{ t('analysis.recorded.sens.none') }}</p>
      <template v-else>
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2 tw:px-4 tw:text-2xs tw:text-ink-3">
          <ClassificationBadge :result="String(analysis.label ?? '')" :label="String(analysis.label ?? '')" />
          <span>{{ t('analysis.recorded.sens.caption', { run: analysis.run_id, threshold: (curves?.reference_thresholds_db ?? []).join(', ') || '—' }) }}</span>
        </div>
        <Chart :option="sensOption" height="300px" export-name="coverage-vs-threshold" />
        <details class="tw:px-4 tw:pb-3">
          <summary class="tw:cursor-pointer tw:text-xs tw:text-ink-2">{{ t('analysis.recorded.sens.table') }}</summary>
          <RecordedDoc :blocks="(analysis.markdown as Record<string, unknown>[]) ?? []" />
        </details>
      </template>
    </section>

    <!-- height sensitivity -->
    <section class="tw:border-b tw:border-line" aria-labelledby="ra-height" data-testid="recorded-heights">
      <h2 id="ra-height" class="an-sect">{{ t('analysis.recorded.heights.title') }}</h2>
      <p v-if="!heightRows.length" class="tw:px-4 tw:pb-3 tw:text-xs tw:text-ink-3">{{ t('analysis.recorded.heights.none') }}</p>
      <article v-for="h in heightRows" :key="String(h.name)" class="tw:pb-3">
        <p class="tw:mx-4 tw:mb-2 tw:rounded-control tw:border tw:border-warn/40 tw:bg-warn/5 tw:px-3 tw:py-2 tw:text-xs" role="note">
          <bdi dir="ltr" lang="en">{{ h.note }}</bdi> · {{ t('analysis.recorded.heights.criterion') }}
        </p>
        <p class="tw:px-4 tw:text-2xs tw:text-ink-3"><bdi dir="ltr" class="mono">{{ h.name }}</bdi> · {{ h.band }} · {{ t('analysis.recorded.heights.sites', { n: h.sites }) }}</p>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('analysis.recorded.heights.model') }}</th>
                <th class="an-num">{{ t('analysis.recorded.heights.meanHeight') }}</th>
                <th class="an-num">{{ t('analysis.recorded.heights.los') }}</th>
                <th class="an-num">{{ t('analysis.recorded.heights.diffraction') }}</th>
                <th v-for="c in (((h.variants as Record<string, unknown>[])[0]?.criteria as Record<string, unknown>[]) ?? [])" :key="String(c.max_path_loss_db)" class="an-num">
                  ≤ <Qty :value="Number(c.max_path_loss_db)" unit="dB" />
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="v in (h.variants as Record<string, unknown>[])" :key="String(v.model)">
                <td><bdi dir="ltr" class="mono">{{ v.model }}</bdi><span v-if="v.approved === false" class="an-tag an-tag--warn tw:ms-1.5">{{ t('analysis.recorded.heights.unapproved') }}</span></td>
                <td class="an-num"><Qty :value="typeof (v.building_height_m as Record<string, number>)?.mean === 'number' ? (v.building_height_m as Record<string, number>).mean!.toFixed(1) : null" unit="m" /></td>
                <td class="an-num"><Qty :value="pct(v.los_fraction_any_site)" unit="%" /></td>
                <td class="an-num"><Qty :value="pct(v.diffraction_only_fraction)" unit="%" /></td>
                <td v-for="c in (v.criteria as Record<string, unknown>[])" :key="String(c.max_path_loss_db)" class="an-num">
                  <Qty :value="pct(c.share_all_sites)" unit="%" />
                  <span class="tw:block tw:text-2xs" :class="c.target_reached ? 'tw:text-ink-3' : 'tw:text-warn'">{{ c.target_reached ? t('analysis.recorded.heights.sitesFor', { n: c.greedy_sites }) : t('analysis.recorded.heights.notReached', { n: c.greedy_sites }) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </section>

    <!-- limitations -->
    <section class="tw:pb-4" aria-labelledby="ra-lim" data-testid="recorded-limitations">
      <h2 id="ra-lim" class="an-sect">{{ t('analysis.recorded.limitations') }}</h2>
      <ul class="tw:grid tw:list-disc tw:gap-1 tw:ps-8 tw:pe-4 tw:text-xs tw:text-ink-2">
        <li v-for="l in limits.data.value?.items ?? []" :key="l.key">{{ ui.lang === 'ar' ? l.ar : l.en }}</li>
      </ul>
    </section>
  </div>
</template>
