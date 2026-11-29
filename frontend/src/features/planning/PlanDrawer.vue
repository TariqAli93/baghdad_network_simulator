<script setup lang="ts">
/**
 * Bottom drawer of Network Planning: coverage against the number of selected sites for every band (the run's
 * recorded greedy curve, target as a line), and the selection steps of the chosen band. The greedy selection is
 * a heuristic: a sufficient set on these candidates, never a proven minimum.
 */
import { TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import Chart, { type ChartOption } from '@/components/Chart.vue'
import Qty from '@/components/Qty.vue'
import { ghz } from '@/features/projects/util'
import { usePlanningData } from '@/features/planning/data'
import GeneticPanel from '@/features/planning/GeneticPanel.vue'
import LosProfile from '@/features/planning/LosProfile.vue'
import { coverageCurve, degradingAdditions, maxSites } from '@/features/planning/plan'
import PlanHistory from '@/features/planning/PlanHistory.vue'
import ReevaluatePanel from '@/features/planning/ReevaluatePanel.vue'
import SitesVsFrequency from '@/features/planning/SitesVsFrequency.vue'
import { usePlanningStore, type DrawerTab } from '@/features/planning/store'

const emit = defineEmits<{ focusSite: [id: string] }>()
const { t } = useI18n()
const theme = useTheme()
const store = usePlanningStore()
const d = usePlanningData()

const TABS: DrawerTab[] = ['curve', 'history', 'frequency', 'reevaluate', 'genetic', 'profile']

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
    grid: { left: 46, right: 18, top: 44, bottom: 36 },
    legend: { top: 0, type: 'scroll' },
    xAxis: { type: 'value', name: t('planning.chart.x'), nameLocation: 'middle', nameGap: 22, min: 0, max: maxSites(bands.value), minInterval: 1 },
    yAxis: { type: 'value', name: '%', nameGap: 8, min: 0, max: 100, splitNumber: 5 },
    tooltip: { trigger: 'axis', valueFormatter: (v) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) },
    series: bands.value.map((b) => {
      const color = d.colors.value[b.scenario_id] ?? c['ink-2'] ?? '#888'
      const on = d.band.value?.scenario_id === b.scenario_id
      return {
        type: 'line' as const,
        name: `${ghz(b.frequency_hz)} GHz`,
        data: coverageCurve(b),
        showSymbol: true,
        symbolSize: on ? 7 : 5,
        z: on ? 3 : 2,
        lineStyle: { width: on ? 2.4 : 1.4, color, opacity: on ? 1 : 0.75 },
        itemStyle: { color },
        markLine:
          b.target != null && targets.get(b.target) === b.scenario_id
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { type: 'dashed' as const, color: c['ink-2'], width: 1 },
                // numbers only inside the chart (its text is drawn left to right); the caption names the line
                label: { formatter: `${(b.target * 100).toFixed(0)} %`, color: c['ink-2'], fontSize: 10, position: 'insideStartTop' as const },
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
const pct = (v: number | null | undefined) => (v == null ? null : (v * 100).toFixed(1))
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)}`
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:h-[30px] tw:shrink-0 tw:items-stretch tw:border-b tw:border-line" role="tablist" :aria-label="t('planning.drawer.label')">
      <button
        v-for="tab in TABS"
        :key="tab"
        type="button"
        role="tab"
        class="dtab tw:px-3 tw:text-2xs tw:font-medium"
        :class="{ 'dtab--on': store.drawerTab === tab }"
        :aria-selected="store.drawerTab === tab"
        :data-testid="`plan-tab-${tab}`"
        @click="store.drawerTab = tab"
      >
        {{ t(`planning.drawer.${tab}`) }}
      </button>
    </div>
    <PlanHistory v-if="store.drawerTab === 'history'" class="tw:min-h-0 tw:flex-1" />
    <SitesVsFrequency v-else-if="store.drawerTab === 'frequency'" class="tw:min-h-0 tw:flex-1" />
    <ReevaluatePanel v-else-if="store.drawerTab === 'reevaluate'" class="tw:min-h-0 tw:flex-1" />
    <GeneticPanel v-else-if="store.drawerTab === 'genetic'" class="tw:min-h-0 tw:flex-1" />
    <LosProfile
      v-else-if="store.drawerTab === 'profile'"
      class="tw:min-h-0 tw:flex-1"
      :area="d.plan.value?.area ?? null"
      :variant="d.plan.value?.variant ?? null"
      :station="profileStation"
      :point="store.profilePoint"
      :frequency-hz="d.band.value?.frequency_hz ?? null"
    />
    <div v-else class="tw:grid tw:min-h-0 tw:flex-1 tw:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <figure class="tw:m-0 tw:flex tw:min-h-0 tw:min-w-0 tw:flex-col tw:border-e tw:border-line tw:p-2">
        <figcaption class="tw:flex tw:items-baseline tw:gap-2 tw:px-1 tw:text-2xs">
          <span class="tw:font-semibold tw:text-ink-2">{{ t('planning.chart.title') }}</span>
          <span class="tw:truncate tw:text-ink-3">{{ t('planning.chart.note') }}</span>
          <span v-if="bands.length" class="tw:ms-auto tw:flex tw:shrink-0 tw:items-center tw:gap-1.5 tw:text-ink-3"><span class="dash" aria-hidden="true" />{{ t('planning.chart.targetLine') }}</span>
        </figcaption>
        <p v-if="!bands.length" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('planning.noPlanSelected') }}</p>
        <Chart v-else :option="option" class="tw:min-h-0 tw:flex-1" export-name="coverage-vs-sites" />
      </figure>

      <div class="tw:flex tw:min-h-0 tw:min-w-0 tw:flex-col">
        <div class="tw:flex tw:h-[30px] tw:shrink-0 tw:items-center tw:gap-2 tw:border-b tw:border-line tw:px-3 tw:text-2xs">
          <span class="tw:font-semibold tw:text-ink-2">{{ t('planning.steps.title') }}</span>
          <template v-if="d.band.value">
            <span class="sw" :style="{ background: d.colors.value[d.band.value.scenario_id] ?? 'transparent' }" aria-hidden="true" />
            <Qty :value="ghz(d.band.value.frequency_hz)" unit="GHz" />
            <span v-if="d.band.value.evaluations != null" class="tw:ms-auto tw:text-ink-3">{{ t('planning.steps.evaluations', { n: d.band.value.evaluations }) }}</span>
          </template>
        </div>
        <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
          <p v-if="!d.band.value" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('planning.noPlanSelected') }}</p>
          <p v-else-if="!steps.length" class="tw:p-3 tw:text-xs tw:text-ink-3">{{ t('planning.steps.empty') }}</p>
          <table v-else class="tbl tw:w-full tw:text-xs">
            <thead class="tw:sticky tw:top-0 tw:bg-surface-variant tw:text-ink-2">
              <tr>
                <th class="tw:ps-3 tw:pe-2 tw:py-1 tw:text-end tw:font-medium">{{ t('planning.steps.step') }}</th>
                <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('planning.steps.candidate') }}</th>
                <th class="tw:px-2 tw:text-start tw:font-medium">{{ t('planning.building') }}</th>
                <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('planning.steps.before') }}</th>
                <th class="tw:px-2 tw:text-end tw:font-medium">{{ t('planning.steps.after') }}</th>
                <th class="tw:pe-3 tw:ps-2 tw:text-end tw:font-medium">{{ t('planning.steps.change') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in steps" :key="s.step" data-testid="plan-step" class="tbl__row tw:cursor-pointer" :class="{ 'tbl__row--bad': s.change < 0, 'tbl__row--on': store.selectedSite === s.candidate }" @click="emit('focusSite', s.candidate)">
                <td class="tw:ps-3 tw:pe-2 tw:py-1 tw:text-end"><span class="num">{{ s.step }}</span></td>
                <td class="tw:px-2"><bdi dir="ltr" class="mono">{{ s.candidate }}</bdi></td>
                <td class="tw:px-2"><bdi dir="ltr" class="mono tw:text-2xs! tw:text-ink-2">{{ building(s.candidate) }}</bdi></td>
                <td class="tw:px-2 tw:text-end tw:text-ink-2"><Qty :value="pct(s.coverage_before)" unit="%" /></td>
                <td class="tw:px-2 tw:text-end tw:font-semibold"><Qty :value="pct(s.coverage_after)" unit="%" /></td>
                <td class="tw:pe-3 tw:ps-2 tw:text-end" :class="s.change < 0 ? 'tw:text-bad' : 'tw:text-ok'">
                  <TriangleAlert v-if="s.change < 0" :size="12" class="tw:me-1 tw:inline" :aria-label="t('planning.steps.loweredShort')" />
                  <Qty :value="signed(s.change)" unit="pt" />
                </td>
              </tr>
            </tbody>
            <tfoot v-if="reference !== null">
              <tr class="tw:text-ink-3">
                <td colspan="4" class="tw:ps-3 tw:pe-2 tw:py-1 tw:text-2xs">{{ t('planning.steps.reference') }}</td>
                <td class="tw:px-2 tw:text-end tw:text-2xs"><Qty :value="pct(reference)" unit="%" /></td>
                <td />
              </tr>
            </tfoot>
          </table>

          <div v-if="d.band.value" class="tw:grid tw:gap-1.5 tw:px-3 tw:py-2 tw:text-2xs">
            <p v-if="lowered.length" class="flag flag--bad">{{ t('planning.steps.lowered', { n: lowered.length }) }}</p>
            <div v-if="degrading.length" class="flag flag--warn">
              <p>{{ t('planning.steps.degrading', { n: degrading.length }) }}</p>
              <ul class="tw:mt-0.5 tw:list-none tw:ps-0">
                <li v-for="(g, i) in degrading" :key="i">
                  {{ t('planning.steps.degradingItem', { step: g.step ?? '—' }) }}
                  <bdi dir="ltr" class="mono">{{ g.candidate }}</bdi>
                  <Qty :value="g.change == null ? null : signed(g.change)" unit="pt" />
                </li>
              </ul>
            </div>
            <p v-else-if="steps.length" class="tw:text-ink-3">{{ t('planning.steps.noneLowered') }}</p>
            <p class="tw:text-ink-3">{{ t('planning.greedyNote') }}</p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dtab {
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 -2px 0 transparent;
}
.dtab--on {
  color: rgb(var(--v-theme-ink));
  box-shadow: inset 0 -2px 0 rgb(var(--v-theme-primary));
}
.tbl td,
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
}
.tbl__row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.tbl__row--on {
  background: rgb(var(--v-theme-primary) / 0.08);
}
.tbl__row--bad {
  background: rgb(var(--v-theme-error) / 0.06);
}
.dash {
  inline-size: 16px;
  border-block-start: 1px dashed rgb(var(--v-theme-ink-2));
}
.sw {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 2px;
  flex: none;
}
.flag {
  border-radius: 4px;
  padding: 5px 8px;
}
.flag--bad {
  color: rgb(var(--v-theme-error));
  background: rgb(var(--v-theme-error) / 0.08);
}
.flag--warn {
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-warning) / 0.1);
  border: 1px solid rgb(var(--v-theme-warning) / 0.3);
}
</style>
