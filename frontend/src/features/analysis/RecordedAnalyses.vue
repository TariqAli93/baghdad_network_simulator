<script setup lang="ts">
/**
 * Comparison › recorded analyses (legacy Comparison page tabs "3GPP model check", "Sensitivity Analysis",
 * "Limitations"), a Folio page: the TR 38.901 RMSE of the latest comparison (model-to-model, category 2), the
 * threshold × load sensitivity sweeps of scripts/run_sensitivity.py (coverage vs SINR threshold at one load, all sites
 * and site 1 alone; the reference threshold is the record's sourced value), the height-model comparisons of
 * scripts/run_height_sensitivity.py (their own path-loss criterion, illustrative), and the general limitations.
 */
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetHeightSensitivity, useGetLimitations, useGetSensitivity, useGetValidation } from '@/api/generated/analysis/analysis'
import { useGetPresentation, useListTechnologies } from '@/api/generated/catalog/catalog'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Folio from '@/components/Folio.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { tooltip } from '@/features/analysis/chart'
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import { curvePoints, curvesAt, rmseSeries, type CurvesAtLoad, type RmseRow } from '@/features/analysis/recorded'
import { useAnalysisStore } from '@/features/analysis/store'
import { errorMessage, ghz, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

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
const c = computed(() => theme.current.value.colors as Record<string, string>)
const fail = (e: unknown) => (e ? errorMessage(e, t('common.offline')) : null)

// ------------------------------------------------------------------ TR 38.901 RMSE (recorded)
const rows = computed(() => (validation.data.value?.rows ?? []) as unknown as RmseRow[])
const bands = computed(() => [...new Set(rows.value.map((r) => r.scenario_id))].sort((a, b) => (freq(a) ?? 0) - (freq(b) ?? 0)))
const rmseOption = computed<ChartOption>(() => {
  const lut = presentation.data.value?.colormaps.diverging ?? []
  const tone = { LOS: lut[40] ?? c.value.ink, NLOS: lut[215] ?? c.value.error }
  const series = (['UMa', 'UMi'] as const).flatMap((model) =>
    (['LOS', 'NLOS'] as const).map((cls) => ({
      type: 'line' as const,
      name: `${model} ${cls}`,
      data: rmseSeries(rows.value, model, cls, bands.value),
      symbol: cls === 'LOS' ? 'circle' : 'rect',
      symbolSize: 8,
      lineStyle: { width: 2, type: model === 'UMa' ? ('solid' as const) : ('dashed' as const), color: tone[cls] },
      itemStyle: { color: tone[cls] },
    })),
  )
  return {
    grid: { left: 44, right: 16, top: 40, bottom: 32 },
    legend: { type: 'scroll' },
    xAxis: { type: 'category', data: bands.value.map(bandLabel), axisTick: { show: false } },
    yAxis: { type: 'value', name: 'dB', min: 0 },
    tooltip: tooltip(c.value, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} dB` : '—') }),
    series,
  }
})

// ------------------------------------------------------------------ threshold × load sensitivity (recorded)
const analysis = computed(() => sensitivity.data.value?.analyses[0] ?? null)
const loads = computed(() => (analysis.value?.loads ?? []) as number[])
watch(
  loads,
  (l) => {
    if (l.length && !l.includes(store.sensLoad ?? Number.NaN)) store.sensLoad = l[0]!
  },
  { immediate: true },
)
const loadOptions = computed(() => loads.value.map((l) => ({ value: l, label: t('analysis.recorded.sens.loadN', { load: l }) })))
const curves = computed(() => curvesAt((analysis.value?.curves ?? []) as unknown as CurvesAtLoad[], store.sensLoad))
const labels = computed(() => (analysis.value?.labels ?? {}) as Record<string, string>)
const sensOption = computed<ChartOption>(() => {
  const cv = curves.value
  if (!cv) return {}
  const refs = cv.reference_thresholds_db
  return {
    grid: { left: 44, right: 16, top: 52, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'value', name: t('analysis.recorded.sens.thresholdAxis'), nameLocation: 'middle', nameGap: 24 },
    yAxis: { type: 'value', name: '%', min: 0, max: 100 },
    tooltip: tooltip(c.value, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) }),
    series: cv.scenarios.flatMap((s, i) => [
      {
        type: 'line' as const,
        name: `${labels.value[s.scenario] ?? s.scenario} — ${t('analysis.recorded.sens.allSites')}`,
        data: curvePoints(s, 'all'),
        lineStyle: { color: colors.value[s.scenario] ?? c.value.ink, width: 2 },
        itemStyle: { color: colors.value[s.scenario] ?? c.value.ink },
        markLine:
          i === 0 && refs.length
            ? { silent: true, symbol: 'none', lineStyle: { type: 'dashed' as const, color: c.value['ink-2'] }, label: { formatter: `${t('analysis.recorded.sens.reference')} {c} dB`, fontSize: 11, color: c.value['ink-2'] }, data: refs.map((x) => ({ xAxis: x })) }
            : undefined,
      },
      {
        type: 'line' as const,
        name: `${labels.value[s.scenario] ?? s.scenario} — ${t('analysis.recorded.sens.site1')}`,
        data: curvePoints(s, 'site1'),
        showSymbol: false,
        lineStyle: { color: colors.value[s.scenario] ?? c.value.ink, width: 1.25, type: 'dotted' as const },
        itemStyle: { color: colors.value[s.scenario] ?? c.value.ink },
      },
    ]),
  }
})

const heightRows = computed(() => heights.data.value?.analyses ?? [])
type Crit = { max_path_loss_db: number; share_all_sites: number | null; target_reached: boolean; greedy_sites: number }
const criteriaOf = (v: Record<string, unknown>) => (v.criteria ?? []) as Crit[]
const meanHeight = (v: Record<string, unknown>) => {
  const h = (v.building_height_m ?? {}) as Record<string, number>
  return typeof h.mean === 'number' ? h.mean.toFixed(1) : null
}
</script>

<template>
  <Folio :kicker="t('analysis.recorded.kicker')" :title="t('analysis.mode.recorded')" :description="t('analysis.recorded.description')" :measure="1240" testid="recorded-analyses">
    <!-- TR 38.901 RMSE -->
    <AnSection id="ra-tr" :title="t('analysis.recorded.tr.title')">
      <StateBlock v-if="validation.isPending.value" kind="loading" :title="t('analysis.state.loading')" compact plain />
      <StateBlock v-else-if="validation.error.value" kind="error" :title="t('analysis.recorded.failed')" :text="fail(validation.error.value)" compact />
      <StateBlock v-else-if="!rows.length" kind="empty" :title="t('analysis.validation.tr.none')" compact plain />
      <template v-else>
        <p class="at-note">{{ t('analysis.recorded.tr.caption', { folder: validation.data.value?.latest_tr38901 ?? '—' }) }}</p>
        <Chart :option="rmseOption" height="260px" export-name="tr38901-rmse" :label="t('analysis.recorded.tr.title')" />
        <div class="ra__scroll">
          <table class="at-table at-table--compact">
            <caption class="tw:sr-only">{{ t('analysis.recorded.tr.title') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.validation.tr.model') }}</th>
                <th scope="col">{{ t('analysis.validation.tr.band') }}</th>
                <th scope="col">{{ t('analysis.recorded.tr.class') }}</th>
                <th scope="col" class="num">n</th>
                <th scope="col" class="num">{{ t('analysis.validation.tr.mean') }} <span class="ra__unit">dB</span></th>
                <th scope="col" class="num">σ <span class="ra__unit">dB</span></th>
                <th scope="col" class="num">RMSE <span class="ra__unit">dB</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in validation.data.value?.rows ?? []" :key="i">
                <td><bdi dir="ltr">{{ r.model }}</bdi></td>
                <td><bdi dir="ltr" class="num">{{ bandLabel(String(r.scenario_id)) }}</bdi></td>
                <td><bdi dir="ltr">{{ r.class }}</bdi></td>
                <td class="num">{{ r.n }}</td>
                <td class="num"><bdi dir="ltr">{{ typeof r.mean_error_db === 'number' ? r.mean_error_db.toFixed(1).replace('-', '−') : '—' }}</bdi></td>
                <td class="num">{{ typeof r.std_db === 'number' ? r.std_db.toFixed(1) : '—' }}</td>
                <td class="num ra__strong">{{ typeof r.rmse_db === 'number' ? r.rmse_db.toFixed(1) : '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </AnSection>

    <!-- threshold × load sensitivity -->
    <AnSection id="ra-sens" :title="t('analysis.recorded.sens.title')" testid="recorded-sensitivity">
      <template v-if="loads.length > 1" #actions>
        <Segmented :model-value="store.sensLoad ?? loads[0]!" :options="loadOptions" :label="t('analysis.recorded.sens.load')" size="sm" @update:model-value="(l) => (store.sensLoad = l)" />
      </template>
      <StateBlock v-if="sensitivity.isPending.value" kind="loading" :title="t('analysis.state.loading')" compact plain />
      <StateBlock v-else-if="!analysis" kind="empty" :title="t('analysis.recorded.sens.noneTitle')" :text="t('analysis.recorded.sens.none')" compact plain data-testid="recorded-sensitivity-none" />
      <template v-else>
        <div class="ra__badges">
          <ClassificationBadge :result="String(analysis.label ?? '')" :label="String(analysis.label ?? '')" />
          <span class="at-note">{{ t('analysis.recorded.sens.caption', { run: analysis.run_id, threshold: (curves?.reference_thresholds_db ?? []).join(', ') || '—' }) }}</span>
        </div>
        <Chart :option="sensOption" height="300px" export-name="coverage-vs-threshold" :label="t('analysis.recorded.sens.title')" />
        <details class="ra__details">
          <summary>{{ t('analysis.recorded.sens.table') }}</summary>
          <RecordedDoc :blocks="(analysis.markdown as Record<string, unknown>[]) ?? []" />
        </details>
      </template>
    </AnSection>

    <!-- height sensitivity -->
    <AnSection id="ra-height" :title="t('analysis.recorded.heights.title')" testid="recorded-heights">
      <StateBlock v-if="heights.isPending.value" kind="loading" :title="t('analysis.state.loading')" compact plain />
      <StateBlock v-else-if="!heightRows.length" kind="empty" :title="t('analysis.recorded.heights.noneTitle')" :text="t('analysis.recorded.heights.none')" compact plain />
      <article v-for="h in heightRows" :key="String(h.name)" class="ra__height">
        <p class="at-callout at-callout--warn" role="note">
          <bdi dir="ltr" lang="en">{{ h.note }}</bdi> · {{ t('analysis.recorded.heights.criterion') }}
        </p>
        <p class="at-note"><bdi dir="ltr">{{ h.name }}</bdi> · {{ h.band }} · {{ t('analysis.recorded.heights.sites', { n: h.sites }) }}</p>
        <div class="ra__scroll">
          <table class="at-table at-table--compact">
            <caption class="tw:sr-only">{{ t('analysis.recorded.heights.title') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.recorded.heights.model') }}</th>
                <th scope="col" class="num">{{ t('analysis.recorded.heights.meanHeight') }} <span class="ra__unit">m</span></th>
                <th scope="col" class="num">{{ t('analysis.recorded.heights.los') }} <span class="ra__unit">%</span></th>
                <th scope="col" class="num">{{ t('analysis.recorded.heights.diffraction') }} <span class="ra__unit">%</span></th>
                <th v-for="cr in criteriaOf(((h.variants as Record<string, unknown>[])[0] ?? {}))" :key="String(cr.max_path_loss_db)" scope="col" class="num">
                  <bdi dir="ltr">≤ {{ cr.max_path_loss_db }} dB</bdi>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="v in (h.variants as Record<string, unknown>[])" :key="String(v.model)">
                <td>
                  <bdi dir="ltr" class="ra__strong">{{ v.model }}</bdi>
                  <span v-if="v.approved === false" class="at-tag at-tag--warn ra__tag">{{ t('analysis.recorded.heights.unapproved') }}</span>
                </td>
                <td class="num">{{ meanHeight(v) ?? '—' }}</td>
                <td class="num">{{ pct(v.los_fraction_any_site) ?? '—' }}</td>
                <td class="num">{{ pct(v.diffraction_only_fraction) ?? '—' }}</td>
                <td v-for="cr in criteriaOf(v)" :key="String(cr.max_path_loss_db)" class="num">
                  <bdi dir="ltr" class="ra__crit">{{ cr.share_all_sites == null ? '—' : `${pct(cr.share_all_sites)} %` }}</bdi>
                  <span class="ra__crit-note" :class="cr.target_reached ? '' : 'ra__warn'">{{ cr.target_reached ? t('analysis.recorded.heights.sitesFor', { n: cr.greedy_sites }) : t('analysis.recorded.heights.notReached', { n: cr.greedy_sites }) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </AnSection>

    <!-- limitations -->
    <AnSection id="ra-lim" :title="t('analysis.recorded.limitations')" testid="recorded-limitations">
      <StateBlock v-if="limits.isPending.value" kind="loading" :title="t('analysis.state.loading')" compact plain />
      <ol v-else class="ra__lims">
        <li v-for="l in limits.data.value?.items ?? []" :key="l.key">{{ ui.lang === 'ar' ? l.ar : l.en }}</li>
      </ol>
    </AnSection>
  </Folio>
</template>

<style scoped>
.ra__scroll {
  overflow-x: auto;
}
.ra__unit {
  font-weight: 500;
}
.ra__strong {
  font-weight: 600;
}
.ra__badges {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.ra__details summary {
  cursor: pointer;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.ra__details[open] summary {
  margin-block-end: 8px;
}
.ra__height {
  display: grid;
  gap: 8px;
}
.ra__height + .ra__height {
  padding-block-start: 12px;
}
.ra__tag {
  margin-inline-start: 6px;
}
.ra__crit {
  display: block;
  white-space: nowrap;
}
.ra__crit-note {
  display: block;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ra__warn {
  color: rgb(var(--v-theme-warning));
}
.ra__lims {
  display: grid;
  gap: 8px;
  max-inline-size: 80ch;
  padding-inline-start: 22px;
  list-style: decimal;
  font-size: 0.875rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
}
.ra__lims li::marker {
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-3));
}
</style>
