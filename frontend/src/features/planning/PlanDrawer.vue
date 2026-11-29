<script setup lang="ts">
/**
 * The planning tools of Network Planning (the bottom sheet's body; the page holds the sheet and its view switch,
 * store.drawerTab). "Curve": coverage against the number of selected sites for every band (the run's recorded greedy
 * curve, the target as a dashed line) beside the selection steps of the chosen band. The other views are their own
 * components: the selection history, sites vs frequency, the re-evaluation from the cache, the genetic algorithm and
 * the line-of-sight profile. The greedy selection is a heuristic: a sufficient set on these candidates, never a proven
 * minimum.
 */
import { TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import Chart, { type ChartOption } from '@/components/Chart.vue'
import StateBlock from '@/components/StateBlock.vue'
import { tooltip } from '@/features/analysis/chart'
import { usePlanningData } from '@/features/planning/data'
import GeneticPanel from '@/features/planning/GeneticPanel.vue'
import LosProfile from '@/features/planning/LosProfile.vue'
import { coverageCurve, degradingAdditions, maxSites } from '@/features/planning/plan'
import PlanHistory from '@/features/planning/PlanHistory.vue'
import ReevaluatePanel from '@/features/planning/ReevaluatePanel.vue'
import SitesVsFrequency from '@/features/planning/SitesVsFrequency.vue'
import { usePlanningStore } from '@/features/planning/store'
import { ghz, pct } from '@/lib/format'

const emit = defineEmits<{ focusSite: [id: string] }>()
const { t } = useI18n()
const theme = useTheme()
const store = usePlanningStore()
const d = usePlanningData()

// the line-of-sight profile: the selected site's antenna (its recorded height) to the last point inspected on the map
const profileStation = computed(() => {
  const r = d.roofs.value.find((x) => x.id === store.selectedSite)
  return r && r.antennaHeightM != null ? { station_id: r.id, lon: r.lon, lat: r.lat, antenna_height_m: r.antennaHeightM } : null
})
const bands = computed(() => d.plan.value?.bands ?? [])
const option = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const targets = new Map<number, string>()
  for (const b of bands.value) if (b.target != null && !targets.has(b.target)) targets.set(b.target, b.scenario_id)
  return {
    grid: { left: 44, right: 16, top: 48, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'value', name: t('planning.chart.x'), nameLocation: 'middle', nameGap: 24, min: 0, max: maxSites(bands.value), minInterval: 1 },
    yAxis: { type: 'value', name: '%', nameGap: 8, min: 0, max: 100, splitNumber: 5 },
    tooltip: tooltip(c, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) }),
    series: bands.value.map((b) => {
      const color = d.colors.value[b.scenario_id] ?? c['ink-2'] ?? '#888'
      const on = d.band.value?.scenario_id === b.scenario_id
      return {
        type: 'line' as const,
        name: `${ghz(b.frequency_hz)} GHz`,
        data: coverageCurve(b),
        showSymbol: true,
        symbolSize: on ? 8 : 6,
        z: on ? 3 : 2,
        lineStyle: { width: on ? 2.5 : 1.5, color, opacity: on ? 1 : 0.7 },
        itemStyle: { color, borderColor: c.surface, borderWidth: 1.5 },
        markLine:
          b.target != null && targets.get(b.target) === b.scenario_id
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { type: 'dashed' as const, color: c['ink-2'], width: 1 },
                // numbers only inside the chart (its text is drawn left to right); the caption names the line
                label: { formatter: `${(b.target * 100).toFixed(0)} %`, color: c['ink-2'], fontSize: 11, position: 'insideStartTop' as const },
                data: [{ yAxis: b.target * 100 }],
              }
            : undefined,
      }
    }),
  }
})

const steps = computed(() => d.band.value?.steps ?? [])
const degrading = computed(() => (d.band.value ? degradingAdditions(d.band.value) : []))
const lowered = computed(() => steps.value.filter((s) => s.change < 0))
const reference = computed(() => {
  const r = d.band.value?.all_candidates_reference as Record<string, unknown> | null | undefined
  const v = r?.coverage_fraction
  return typeof v === 'number' ? v : null
})
const building = (id: string) => d.roofs.value.find((r) => r.id === id)?.buildingId ?? '—'
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)}`
</script>

<template>
  <div class="pd" :data-tab="store.drawerTab">
    <PlanHistory v-if="store.drawerTab === 'history'" class="pd__view" />
    <SitesVsFrequency v-else-if="store.drawerTab === 'frequency'" class="pd__view" />
    <ReevaluatePanel v-else-if="store.drawerTab === 'reevaluate'" class="pd__view" />
    <GeneticPanel v-else-if="store.drawerTab === 'genetic'" class="pd__view" />
    <LosProfile
      v-else-if="store.drawerTab === 'profile'"
      class="pd__view"
      :area="d.plan.value?.area ?? null"
      :variant="d.plan.value?.variant ?? null"
      :station="profileStation"
      :point="store.profilePoint"
      :frequency-hz="d.band.value?.frequency_hz ?? null"
    />
    <div v-else class="pd__view pd__split">
      <figure class="pd__fig">
        <figcaption class="pd__cap">
          <span class="pd__cap-title">{{ t('planning.chart.title') }}</span>
          <span class="pd__cap-note">{{ t('planning.chart.note') }}</span>
          <span v-if="bands.length" class="pd__cap-key"><span class="pd__dash" aria-hidden="true" />{{ t('planning.chart.targetLine') }}</span>
        </figcaption>
        <StateBlock v-if="!bands.length" kind="empty" :title="t('planning.noPlanSelected')" compact plain />
        <Chart v-else :option="option" class="pd__chart" export-name="coverage-vs-sites" :label="t('planning.chart.title')" />
      </figure>

      <div class="pd__side">
        <div class="pd__side-head">
          <span class="pd__cap-title">{{ t('planning.steps.title') }}</span>
          <template v-if="d.band.value">
            <span class="pd__sw" :style="{ background: d.colors.value[d.band.value.scenario_id] ?? 'transparent' }" aria-hidden="true" />
            <bdi dir="ltr" class="num">{{ ghz(d.band.value.frequency_hz) }} GHz</bdi>
            <span v-if="d.band.value.evaluations != null" class="pd__cap-note pd__end">{{ t('planning.steps.evaluations', { n: d.band.value.evaluations }) }}</span>
          </template>
        </div>
        <div class="pd__scroll">
          <StateBlock v-if="!d.band.value" kind="empty" :title="t('planning.noPlanSelected')" compact plain />
          <StateBlock v-else-if="!steps.length" kind="empty" :title="t('planning.steps.empty')" compact plain />
          <table v-else class="at-table at-table--compact">
            <caption class="tw:sr-only">{{ t('planning.steps.title') }}</caption>
            <thead>
              <tr>
                <th scope="col" class="num">{{ t('planning.steps.step') }}</th>
                <th scope="col">{{ t('planning.steps.candidate') }}</th>
                <th scope="col">{{ t('planning.building') }}</th>
                <th scope="col" class="num">{{ t('planning.steps.before') }} <span class="pd__unit">%</span></th>
                <th scope="col" class="num">{{ t('planning.steps.after') }} <span class="pd__unit">%</span></th>
                <th scope="col" class="num">{{ t('planning.steps.change') }} <span class="pd__unit">pt</span></th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="s in steps"
                :key="s.step"
                data-testid="plan-step"
                tabindex="0"
                :aria-selected="store.selectedSite === s.candidate"
                :class="{ 'pd__row--bad': s.change < 0 }"
                @click="emit('focusSite', s.candidate)"
                @keydown.enter.prevent="emit('focusSite', s.candidate)"
              >
                <td class="num">{{ s.step }}</td>
                <td><bdi dir="ltr" class="pd__id">{{ s.candidate }}</bdi></td>
                <td><bdi dir="ltr" class="pd__quiet">{{ building(s.candidate) }}</bdi></td>
                <td class="num pd__quiet"><bdi dir="ltr">{{ pct(s.coverage_before) ?? '—' }}</bdi></td>
                <td class="num pd__strong"><bdi dir="ltr">{{ pct(s.coverage_after) ?? '—' }}</bdi></td>
                <td class="num" :class="s.change < 0 ? 'pd__bad' : 'pd__ok'">
                  <span class="pd__change">
                    <TriangleAlert v-if="s.change < 0" :size="12" role="img" :aria-label="t('planning.steps.loweredShort')" />
                    <bdi dir="ltr">{{ signed(s.change) }}</bdi>
                  </span>
                </td>
              </tr>
            </tbody>
            <tfoot v-if="reference !== null">
              <tr>
                <td colspan="4" class="pd__quiet">{{ t('planning.steps.reference') }}</td>
                <td class="num pd__quiet"><bdi dir="ltr">{{ pct(reference) }}</bdi></td>
                <td />
              </tr>
            </tfoot>
          </table>

          <div v-if="d.band.value" class="pd__notes">
            <p v-if="lowered.length" class="at-callout at-callout--bad">{{ t('planning.steps.lowered', { n: lowered.length }) }}</p>
            <div v-if="degrading.length" class="at-callout at-callout--warn">
              <p>{{ t('planning.steps.degrading', { n: degrading.length }) }}</p>
              <ul class="pd__list">
                <li v-for="(g, i) in degrading" :key="i">
                  {{ t('planning.steps.degradingItem', { step: g.step ?? '—' }) }}
                  <bdi dir="ltr" class="pd__id">{{ g.candidate }}</bdi>
                  <bdi dir="ltr" class="num">{{ g.change == null ? '—' : signed(g.change) }} pt</bdi>
                </li>
              </ul>
            </div>
            <p v-else-if="steps.length" class="at-note">{{ t('planning.steps.noneLowered') }}</p>
            <p class="at-note">{{ t('planning.greedyNote') }}</p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.pd {
  display: flex;
  flex-direction: column;
  block-size: 100%;
  min-block-size: 0;
  font-size: 0.8125rem;
}
.pd__view {
  flex: 1;
  min-block-size: 0;
}
.pd__split {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
}
.pd__fig {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-block-size: 0;
  min-inline-size: 0;
  margin: 0;
  padding: 10px 12px 8px;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
}
.pd__chart {
  flex: 1;
  min-block-size: 140px;
}
.pd__cap,
.pd__side-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
  font-size: 0.75rem;
}
.pd__cap-title {
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.pd__cap-note {
  color: rgb(var(--v-theme-ink-3));
}
.pd__cap-key {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-inline-start: auto;
  color: rgb(var(--v-theme-ink-3));
}
.pd__dash {
  inline-size: 16px;
  border-block-start: 1px dashed rgb(var(--v-theme-ink-2));
}
.pd__side {
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  min-inline-size: 0;
}
.pd__side-head {
  align-items: center;
  min-block-size: 36px;
  padding: 6px 14px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.pd__end {
  margin-inline-start: auto;
}
.pd__sw {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 50%;
}
.pd__scroll {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
}
.pd__unit {
  font-weight: 500;
}
.pd__id {
  font-weight: 500;
}
.pd__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.pd__strong {
  font-weight: 600;
}
.pd__ok {
  color: rgb(var(--v-theme-success));
}
.pd__bad {
  color: rgb(var(--v-theme-error));
}
.pd__row--bad td {
  background: rgba(var(--v-theme-error), 0.05);
}
.pd__change {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.pd__notes {
  display: grid;
  gap: 8px;
  padding: 10px 14px 14px;
}
.pd__list {
  display: grid;
  gap: 2px;
  margin-block-start: 4px;
}
</style>
