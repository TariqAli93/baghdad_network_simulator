<script setup lang="ts">
/**
 * Sites needed vs frequency: the sites the SINR greedy selected per band, one line per saved plan with its recorded
 * threshold, load and dataset variant (bns.app.evidence.sites_vs_frequency). Labelled "greedy, not a minimum"; a
 * plan that overrode a value is a sensitivity case (dashed). A plan is a series, not a scenario: its colour is the
 * backend's categorical palette in a fixed order (/presentation site_colors).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetSitesVsFrequency } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import StateBlock from '@/components/StateBlock.vue'
import { seriesColor, tooltip } from '@/features/analysis/chart'
import { seriesCase, seriesPoints } from '@/features/planning/reevaluate'
import { usePlanInStudio } from '@/features/planning/studioLink'
import { errorMessage, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const theme = useTheme()
const ui = useUiStore()
const planInStudio = usePlanInStudio()
const data = useGetSitesVsFrequency({ query: { staleTime: 60_000 } })
const presentation = useGetPresentation({ query: { staleTime: Infinity, gcTime: 30 * 60_000 } })
const series = computed(() => data.data.value?.series ?? [])
const loadError = computed(() => (data.error.value ? errorMessage(data.error.value, t('common.offline')) : null))

function name(s: (typeof series.value)[number]): string {
  const c = seriesCase(s)
  return `${c.variant} · ${t('planning.freq.case', { threshold: c.threshold, load: c.load })}${s.sensitivity ? ` (${t('planning.freq.sensitivity')})` : ''}`
}
const color = (i: number) => seriesColor(presentation.data.value?.site_colors, i, (theme.current.value.colors as Record<string, string>)['ink-2'] ?? '#888')

const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  return {
    grid: { left: 40, right: 16, top: series.value.length > 2 ? 56 : 36, bottom: 36 },
    legend: { type: 'scroll' },
    xAxis: { type: 'log', name: 'GHz', nameLocation: 'middle', nameGap: 22, logBase: 10, min: 1, max: 40 },
    yAxis: { type: 'value', name: t('planning.sites'), minInterval: 1, min: 0 },
    tooltip: tooltip(c, { trigger: 'item' }),
    series: series.value.map((s, i) => ({
      type: 'line' as const,
      name: name(s),
      data: seriesPoints(s),
      showSymbol: true,
      symbolSize: 7,
      lineStyle: { width: 2, type: s.sensitivity ? ('dashed' as const) : ('solid' as const), color: color(i) },
      itemStyle: { color: color(i), borderColor: c.surface, borderWidth: 1.5 },
    })),
  }
})
const reason = (p: { stopped_because: string | null; stopped_because_ar: string | null }) => (ui.lang === 'ar' ? (p.stopped_because_ar ?? p.stopped_because) : p.stopped_because)
</script>

<template>
  <div class="sf" data-testid="sites-vs-frequency">
    <figure class="sf__fig">
      <figcaption class="sf__cap">
        <span class="sf__title">{{ t('planning.freq.title') }}</span>
        <span class="at-tag at-tag--warn" data-testid="sites-vs-frequency-method">{{ t('planning.freq.method') }}</span>
      </figcaption>
      <StateBlock v-if="data.isPending.value" kind="loading" :title="t('planning.freq.loading')" compact plain />
      <StateBlock v-else-if="loadError" kind="error" :title="t('planning.freq.failed')" :text="loadError" compact>
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="data.refetch()">{{ t('common.retry') }}</button>
      </StateBlock>
      <StateBlock v-else-if="!series.length" kind="empty" :title="t('planning.state.noPlans')" compact plain>
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="sites-vs-frequency-plan" @click="planInStudio('autoplan')">{{ t('planning.run') }}</button>
      </StateBlock>
      <Chart v-else :option="option" class="sf__chart" export-name="sites-vs-frequency" :label="t('planning.freq.title')" />
    </figure>
    <div class="sf__side">
      <table v-if="series.length" class="at-table at-table--compact">
        <caption class="tw:sr-only">{{ t('planning.freq.title') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('planning.freq.plan') }}</th>
            <th scope="col" class="num">GHz</th>
            <th scope="col" class="num">{{ t('planning.sites') }}</th>
            <th scope="col" class="num">{{ t('planning.coverage') }} <span class="sf__unit">%</span></th>
            <th scope="col">{{ t('planning.stop') }}</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(s, si) in series" :key="s.run">
            <tr v-for="(p, i) in s.points" :key="`${s.run}-${p.scenario_id}`" :class="{ 'sf__first': i === 0 }">
              <th v-if="i === 0" scope="rowgroup" :rowspan="s.points.length" class="sf__plan" :title="s.run">
                <span class="sf__plan-name">
                  <span class="sf__sw" :class="{ 'sf__sw--dash': s.sensitivity }" :style="{ '--c': color(si) }" aria-hidden="true" />
                  <bdi dir="ltr">{{ seriesCase(s).variant }}</bdi>
                </span>
                <span class="sf__quiet">{{ t('planning.freq.case', { threshold: seriesCase(s).threshold, load: seriesCase(s).load }) }} · <bdi dir="ltr">{{ s.profile }} · {{ s.backend }}</bdi></span>
                <span v-if="s.sensitivity" class="sf__sens">{{ t('planning.freq.sensitivity') }}</span>
              </th>
              <td class="num"><bdi dir="ltr">{{ p.frequency_ghz }}</bdi></td>
              <td class="num sf__strong">{{ p.sites }}</td>
              <td class="num"><bdi dir="ltr">{{ pct(p.coverage) ?? '—' }}</bdi></td>
              <td class="sf__reason">{{ reason(p) ?? '—' }}</td>
            </tr>
          </template>
        </tbody>
      </table>
      <p class="at-note sf__note">{{ t('planning.freq.note') }}</p>
    </div>
  </div>
</template>

<style scoped>
.sf {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  min-block-size: 0;
  font-size: 0.8125rem;
}
.sf__fig {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-block-size: 0;
  min-inline-size: 0;
  margin: 0;
  padding: 10px 12px 8px;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
}
.sf__cap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}
.sf__title {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.sf__chart {
  flex: 1;
  min-block-size: 140px;
}
.sf__side {
  min-block-size: 0;
  overflow: auto;
}
.sf__unit {
  font-weight: 500;
}
.sf__first td,
.sf__first th {
  border-block-start: 1px solid rgb(var(--v-theme-border-strong));
}
.sf__plan {
  position: static;
  display: table-cell;
  vertical-align: top;
  font-size: 0.75rem;
  font-weight: 500;
  white-space: normal;
  color: rgb(var(--v-theme-ink));
  background: transparent;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.sf__plan-name {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}
.sf__plan > span {
  display: block;
}
.sf__plan > .sf__plan-name {
  display: flex;
}
.sf__sw {
  flex: none;
  inline-size: 14px;
  block-size: 0;
  border-block-start: 2px solid var(--c);
}
.sf__sw--dash {
  border-block-start-style: dashed;
}
.sf__quiet {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 400;
}
.sf__sens {
  color: rgb(var(--v-theme-class-sensitivity));
}
.sf__strong {
  font-weight: 600;
}
.sf__reason {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.sf__note {
  padding: 10px 14px 14px;
}
</style>
