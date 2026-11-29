<script setup lang="ts">
/**
 * Comparison › across runs (legacy Comparison page, "Across runs"; the Folio page's body, the runs are chosen in its
 * index): the comparability check of the core (bns.app.results.differences over COMPARABLE: area, grid, profile,
 * mechanisms, antennas, radio parameters, sensitivity overrides, backend, mode), same sites and same grid against the
 * first run (the reference), and one metric against frequency for every run from its recorded band table. Runs that
 * differ are not the same experiment: the page says so in place and never hides it. A run is a series, not a scenario:
 * its colour is the backend's categorical palette in a fixed order.
 */
import { Columns2 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useCompareRuns } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { RunListItem } from '@/api/generated/model'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { seriesColor, tooltip } from '@/features/analysis/chart'
import { metricValue, type RunMetric } from '@/features/analysis/compare'
import { useAnalysisStore } from '@/features/analysis/store'
import { errorMessage, stamp } from '@/lib/format'

const props = defineProps<{ runs: RunListItem[] }>()
const emit = defineEmits<{ 'update:runIds': [ids: string[]]; ab: [a: string, b: string] }>()
const { t } = useI18n()
const theme = useTheme()
const store = useAnalysisStore()
const presentation = useGetPresentation({ query: { staleTime: Infinity, gcTime: 30 * 60_000 } })

const chosen = computed<string[]>({
  get: () => store.runIds.filter((id) => props.runs.some((r) => r.run_id === id)),
  set: (ids) => emit('update:runIds', ids),
})
const enough = computed(() => chosen.value.length >= 2)
const params = computed(() => ({ runs: chosen.value.join(',') }))
const cmp = useCompareRuns(params, { query: { enabled: enough, staleTime: 60_000, retry: false } })
const errorText = computed(() => (cmp.error.value ? errorMessage(cmp.error.value, t('common.offline')) : null))
const pair = (id: string) => cmp.data.value?.pairs.find((p) => p.other === id) ?? null

const METRICS: RunMetric[] = ['coverage', 'sinr_median_db', 'rate_p5_mbps', 'rate_median_mbps']
const metricOptions = computed(() => METRICS.map((m) => ({ value: m, label: t(`analysis.runs.metricsShort.${m}`), title: t(`analysis.runs.metrics.${m}`) })))
const color = (i: number) => seriesColor(presentation.data.value?.site_colors, i, (theme.current.value.colors as Record<string, string>)['ink-2'] ?? '#888')
const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const runs = cmp.data.value?.runs ?? []
  return {
    grid: { left: 52, right: 16, top: runs.length > 2 ? 60 : 40, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'log', name: 'GHz', nameLocation: 'middle', nameGap: 24, min: 1, max: 40 },
    yAxis: { type: 'value', name: t(`analysis.runs.metrics.${store.metric}`), scale: store.metric !== 'coverage' },
    tooltip: tooltip(c, { trigger: 'item' }),
    series: runs.map((r, i) => ({
      type: 'line' as const,
      name: `${stamp(r.created_utc)} · ${r.run_id === cmp.data.value?.reference ? t('analysis.runs.reference') : r.kind}`,
      data: r.bands.map((b) => [b.frequency_ghz, metricValue(b as unknown as Record<string, unknown>, store.metric)]).filter(([, y]) => y !== null),
      showSymbol: true,
      symbolSize: 7,
      lineStyle: { width: 2, color: color(i), type: i >= 8 ? ('dashed' as const) : ('solid' as const) },
      itemStyle: { color: color(i), borderColor: c.surface, borderWidth: 1.5 },
    })),
  }
})
const fieldText = (f: string) => t(`analysis.runs.fields.${f.replace(/ \(not recorded\)$/, '').replace(/ /g, '_')}`) + (f.endsWith('(not recorded)') ? ` (${t('analysis.runs.notRecorded')})` : '')
</script>

<template>
  <div class="cr" data-testid="comparison-runs">
    <StateBlock v-if="!enough" kind="empty" :title="t('analysis.runs.needTwo')" :text="`${t('analysis.index.manyNote')} ${t('analysis.runs.selectNote')}`" data-testid="runs-need-two" />
    <StateBlock v-else-if="errorText" kind="error" :title="t('analysis.runs.failed')" :text="errorText">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="cmp.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <StateBlock v-else-if="!cmp.data.value" kind="loading" :title="t('analysis.runs.checking')" />
    <template v-else>
      <AnSection id="cr-check" :title="t('analysis.runs.check')">
        <p
          class="cr__verdict"
          :class="cmp.data.value.comparable ? 'cr__verdict--ok' : 'cr__verdict--warn'"
          role="status"
          data-testid="runs-comparable"
          :data-comparable="cmp.data.value.comparable"
        >
          {{ cmp.data.value.comparable ? t('analysis.runs.comparable') : t('analysis.runs.notComparable') }}
        </p>
        <div class="cr__scroll">
          <table class="at-table at-table--compact">
            <caption class="tw:sr-only">{{ t('analysis.runs.check') }}</caption>
            <thead>
              <tr>
                <th scope="col">{{ t('analysis.runs.run') }}</th>
                <th scope="col">{{ t('analysis.runs.class') }}</th>
                <th scope="col">{{ t('analysis.runs.differs') }}</th>
                <th scope="col">{{ t('analysis.runs.sites') }}</th>
                <th scope="col">{{ t('analysis.runs.grid') }}</th>
                <th scope="col"><span class="tw:sr-only">{{ t('analysis.runs.actions') }}</span></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in cmp.data.value.runs" :key="r.run_id">
                <td>
                  <span class="cr__run">
                    <span class="cr__sw" :style="{ '--c': color(i) }" aria-hidden="true" />
                    <bdi dir="ltr" class="num cr__strong">{{ stamp(r.created_utc) }}</bdi>
                    <span v-if="r.run_id === cmp.data.value.reference" class="at-tag">{{ t('analysis.runs.reference') }}</span>
                  </span>
                  <bdi dir="ltr" class="cr__id" :title="r.run_id">{{ r.run_id }}</bdi>
                </td>
                <td><ClassificationBadge :result="r.classification.result" :label="r.classification.label" compact /></td>
                <template v-if="r.run_id === cmp.data.value.reference">
                  <td colspan="3" class="cr__quiet">{{ t('analysis.runs.isReference') }}</td>
                  <td />
                </template>
                <template v-else>
                  <td class="cr__wrap" :class="pair(r.run_id)?.comparable ? 'cr__ok' : 'cr__warn'" data-testid="runs-differences">
                    {{ pair(r.run_id)?.differences.map(fieldText).join(', ') || t('analysis.runs.none') }}
                  </td>
                  <td :class="pair(r.run_id)?.same_sites ? '' : 'cr__warn'">{{ pair(r.run_id)?.same_sites ? t('analysis.runs.same') : t('analysis.runs.different') }}</td>
                  <td :class="pair(r.run_id)?.same_grid ? '' : 'cr__warn'">{{ pair(r.run_id)?.same_grid ? t('analysis.runs.same') : t('analysis.runs.different') }}</td>
                  <td>
                    <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('analysis.runs.toAbHint')" @click="emit('ab', cmp.data.value!.reference, r.run_id)">
                      <Columns2 :size="14" aria-hidden="true" />{{ t('analysis.runs.toAb') }}
                    </button>
                  </td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
        <template #notes><p>{{ t('analysis.runs.checkNote') }}</p></template>
      </AnSection>

      <AnSection id="cr-metric" :title="t('analysis.runs.vsFrequency')">
        <template #actions>
          <Segmented v-model="store.metric" :options="metricOptions" :label="t('analysis.runs.metric')" size="sm" testid="runs-metric" />
        </template>
        <Chart :option="option" height="320px" export-name="metric-vs-frequency" :label="t('analysis.runs.vsFrequency')" />
        <template #notes><p>{{ t('analysis.runs.chartNote') }}</p></template>
      </AnSection>
    </template>
  </div>
</template>

<style scoped>
.cr {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  font-size: 0.8125rem;
}
.cr__verdict {
  padding: 10px 12px;
  border-radius: 8px;
  font-weight: 500;
  line-height: 1.5;
}
.cr__verdict--ok {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-success), 0.35);
}
.cr__verdict--warn {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.cr__scroll {
  overflow-x: auto;
}
.cr__run {
  display: flex;
  align-items: center;
  gap: 6px;
}
.cr__sw {
  flex: none;
  inline-size: 14px;
  block-size: 0;
  border-block-start: 2.5px solid var(--c);
}
.cr__strong {
  font-weight: 600;
}
.cr__id {
  display: block;
  overflow: hidden;
  max-inline-size: 22rem;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.cr__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.cr__wrap {
  min-inline-size: 14rem;
  white-space: normal;
}
.cr__ok {
  color: rgb(var(--v-theme-success));
}
.cr__warn {
  color: rgb(var(--v-theme-warning));
}
</style>
