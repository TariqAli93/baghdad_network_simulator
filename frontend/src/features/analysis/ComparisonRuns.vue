<script setup lang="ts">
/**
 * Comparison › across runs (legacy Comparison page, "Across runs"): the comparability check of the core
 * (bns.app.results.differences over COMPARABLE: area, grid, profile, mechanisms, antennas, radio parameters,
 * sensitivity overrides, backend, mode), same sites and same grid against the first run (the reference), and one
 * metric against frequency for every run from its recorded band table. Runs that differ are not the same
 * experiment: the screen says so in place and never hides it.
 */
import { Columns2 } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useCompareRuns } from '@/api/generated/analysis/analysis'
import type { RunListItem } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import { metricValue, type RunMetric } from '@/features/analysis/compare'
import { stamp } from '@/features/analysis/runs'
import { useAnalysisStore } from '@/features/analysis/store'
import '@/features/analysis/sheet.css'

const props = defineProps<{ runs: RunListItem[] }>()
const emit = defineEmits<{ 'update:runIds': [ids: string[]]; ab: [a: string, b: string] }>()
const { t } = useI18n()
const theme = useTheme()
const store = useAnalysisStore()

const options = computed(() =>
  props.runs.map((r) => ({ value: r.run_id, title: `${stamp(r.created_utc)} · ${r.kind} · ${r.profile ?? '—'} · ${r.variant ?? '—'}` })),
)
const chosen = computed<string[]>({
  get: () => store.runIds.filter((id) => props.runs.some((r) => r.run_id === id)),
  set: (ids) => emit('update:runIds', ids),
})
const enough = computed(() => chosen.value.length >= 2)
const params = computed(() => ({ runs: chosen.value.join(',') }))
const cmp = useCompareRuns(params, { query: { enabled: enough, staleTime: 60_000, retry: false } })
const errorText = computed(() => {
  const e = cmp.error.value
  return e ? (e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)) : null
})

const METRICS: RunMetric[] = ['coverage', 'sinr_median_db', 'rate_p5_mbps', 'rate_median_mbps']
const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const palette = [c.primary, c.warning, c.success, c.error, c.info, c['ink-2']].filter(Boolean)
  const runs = cmp.data.value?.runs ?? []
  return {
    grid: { left: 48, right: 16, top: runs.length > 2 ? 64 : 40, bottom: 34 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'log', name: 'GHz', nameLocation: 'middle', nameGap: 20, min: 1, max: 40 },
    yAxis: { type: 'value', name: t(`analysis.runs.metrics.${store.metric}`), scale: store.metric !== 'coverage' },
    tooltip: { trigger: 'item' },
    series: runs.map((r, i) => ({
      type: 'line' as const,
      name: `${stamp(r.created_utc)} · ${r.run_id === cmp.data.value?.reference ? t('analysis.runs.reference') : r.kind}`,
      data: r.bands.map((b) => [b.frequency_ghz, metricValue(b as unknown as Record<string, unknown>, store.metric)]).filter(([, y]) => y !== null),
      showSymbol: true,
      lineStyle: { width: 1.6, color: palette[i % palette.length] },
      itemStyle: { color: palette[i % palette.length] },
    })),
  }
})
const fieldText = (f: string) => t(`analysis.runs.fields.${f.replace(/ \(not recorded\)$/, '').replace(/ /g, '_')}`) + (f.endsWith('(not recorded)') ? ` (${t('analysis.runs.notRecorded')})` : '')
</script>

<template>
  <div class="tw:h-full tw:overflow-auto tw:bg-surface" data-testid="comparison-runs">
    <section class="tw:border-b tw:border-line tw:p-4" :aria-label="t('analysis.runs.select')">
      <v-select
        v-model="chosen"
        :items="options"
        item-title="title"
        item-value="value"
        multiple
        chips
        closable-chips
        density="compact"
        hide-details
        :label="t('analysis.runs.select')"
        data-testid="runs-select"
      />
      <p class="tw:mt-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.runs.selectNote') }}</p>
    </section>

    <p v-if="!enough" class="tw:p-4 tw:text-xs tw:text-ink-3" data-testid="runs-need-two">{{ t('analysis.runs.needTwo') }}</p>
    <p v-else-if="errorText" class="tw:p-4 tw:text-xs tw:text-bad" role="alert">{{ t('analysis.loadFailed', { message: errorText }) }}</p>
    <p v-else-if="!cmp.data.value" class="tw:p-4 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <template v-else>
      <section class="tw:border-b tw:border-line" aria-labelledby="cr-check">
        <h2 id="cr-check" class="an-sect">{{ t('analysis.runs.check') }}</h2>
        <p
          class="tw:mx-4 tw:mb-2 tw:rounded-control tw:border tw:px-3 tw:py-2 tw:text-xs"
          :class="cmp.data.value.comparable ? 'tw:border-ok/40 tw:bg-ok/5 tw:text-ok' : 'tw:border-warn/50 tw:bg-warn/5 tw:text-ink'"
          role="status"
          data-testid="runs-comparable"
          :data-comparable="cmp.data.value.comparable"
        >
          {{ cmp.data.value.comparable ? t('analysis.runs.comparable') : t('analysis.runs.notComparable') }}
        </p>
        <div class="tw:overflow-x-auto">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('analysis.runs.run') }}</th>
                <th>{{ t('analysis.runs.class') }}</th>
                <th>{{ t('analysis.runs.differs') }}</th>
                <th>{{ t('analysis.runs.sites') }}</th>
                <th>{{ t('analysis.runs.grid') }}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in cmp.data.value.runs" :key="r.run_id">
                <td>
                  <bdi dir="ltr" class="num">{{ stamp(r.created_utc) }}</bdi>
                  <span v-if="r.run_id === cmp.data.value.reference" class="an-tag tw:ms-1.5">{{ t('analysis.runs.reference') }}</span>
                  <bdi dir="ltr" class="mono tw:block tw:max-w-[22rem] tw:truncate tw:text-2xs tw:text-ink-3" :title="r.run_id">{{ r.run_id }}</bdi>
                </td>
                <td><ClassificationBadge :result="r.classification.result" :label="r.classification.label" /></td>
                <template v-if="r.run_id === cmp.data.value.reference">
                  <td colspan="3" class="tw:text-ink-3">{{ t('analysis.runs.isReference') }}</td>
                  <td />
                </template>
                <template v-else>
                  <td class="tw:whitespace-normal" :class="cmp.data.value.pairs.find((p) => p.other === r.run_id)?.comparable ? 'tw:text-ok' : 'tw:text-warn'" data-testid="runs-differences">
                    {{ cmp.data.value.pairs.find((p) => p.other === r.run_id)?.differences.map(fieldText).join(', ') || t('analysis.runs.none') }}
                  </td>
                  <td>{{ cmp.data.value.pairs.find((p) => p.other === r.run_id)?.same_sites ? t('analysis.runs.same') : t('analysis.runs.different') }}</td>
                  <td>{{ cmp.data.value.pairs.find((p) => p.other === r.run_id)?.same_grid ? t('analysis.runs.same') : t('analysis.runs.different') }}</td>
                  <td>
                    <v-btn size="x-small" variant="text" :prepend-icon="Columns2" @click="emit('ab', cmp.data.value!.reference, r.run_id)">{{ t('analysis.runs.toAb') }}</v-btn>
                  </td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="tw:px-4 tw:py-2 tw:text-2xs tw:text-ink-3">{{ t('analysis.runs.checkNote') }}</p>
      </section>

      <section aria-labelledby="cr-metric">
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-3 tw:pe-4">
          <h2 id="cr-metric" class="an-sect">{{ t('analysis.runs.vsFrequency') }}</h2>
          <v-btn-toggle v-model="store.metric" mandatory density="compact" :aria-label="t('analysis.runs.metric')">
            <v-btn v-for="m in METRICS" :key="m" :value="m" height="26" class="tw:text-xs">{{ t(`analysis.runs.metrics.${m}`) }}</v-btn>
          </v-btn-toggle>
        </div>
        <Chart :option="option" height="320px" export-name="metric-vs-frequency" />
        <p class="tw:px-4 tw:pb-3 tw:text-2xs tw:text-ink-3">{{ t('analysis.runs.chartNote') }}</p>
      </section>
    </template>
  </div>
</template>
