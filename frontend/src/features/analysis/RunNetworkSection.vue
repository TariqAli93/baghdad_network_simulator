<script setup lang="ts">
/**
 * A multi-site run's network against each site alone, the additions that lowered coverage and the coverage growth in
 * the given order, as the run recorded them (GET /analysis/runs/{id}/network). Every non-serving sector interferes:
 * an added site is never assumed to help, and the table shows where one did not.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { useGetRunNetwork } from '@/api/generated/analysis/analysis'
import Chart, { type ChartOption } from '@/components/Chart.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { tooltip } from '@/features/analysis/chart'
import { ghz, pct } from '@/lib/format'

const props = defineProps<{ runId: string; colors: Record<string, string> }>()
const { t } = useI18n()
const theme = useTheme()
const net = useGetRunNetwork(computed(() => props.runId), { query: { enabled: computed(() => !!props.runId), staleTime: Infinity } })
const data = computed(() => (net.data.value?.available ? net.data.value : null))

const colorOf = (id: string) => props.colors[id.split('.')[0]!] ?? props.colors[id] ?? '#888888'
const growth = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const carriers = data.value?.carriers ?? []
  const n = Math.max(1, ...carriers.map((x) => x.growth.length))
  return {
    grid: { left: 44, right: 16, top: 36, bottom: 40 },
    legend: { type: 'scroll' },
    xAxis: { type: 'value', name: t('analysis.network.sitesAxis'), nameLocation: 'middle', nameGap: 24, min: 1, max: n, minInterval: 1 },
    yAxis: { type: 'value', name: '%', min: 0, max: 100 },
    tooltip: tooltip(c, { trigger: 'axis', valueFormatter: (v: unknown) => (typeof v === 'number' ? `${v.toFixed(1)} %` : String(v)) }),
    series: carriers.map((x) => ({
      type: 'line' as const,
      name: `${ghz(x.frequency_hz)} GHz`,
      data: x.growth.map((g, i) => [i + 1, g.coverage == null ? null : Number(g.coverage) * 100]),
      showSymbol: true,
      symbolSize: 7,
      lineStyle: { width: 2, color: colorOf(x.carrier) },
      itemStyle: { color: colorOf(x.carrier), borderColor: c.surface, borderWidth: 1.5 },
    })),
  }
})
const lowered = (x: { additions_that_lowered_coverage: unknown[] }) =>
  x.additions_that_lowered_coverage.map((y) => y as { added_site?: string; change?: number }).filter((y) => y && typeof y.change === 'number')
const signed = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toFixed(1)}`
</script>

<template>
  <AnSection v-if="data" id="an-network" :title="t('analysis.network.title')" testid="run-network">
    <div class="rn__scroll">
      <table class="at-table at-table--compact">
        <caption class="tw:sr-only">{{ t('analysis.network.title') }}</caption>
        <thead>
          <tr>
            <th scope="col">{{ t('analysis.bands.carrier') }}</th>
            <th scope="col" class="num">{{ t('analysis.network.network') }} <span class="rn__unit">%</span></th>
            <th v-for="s in data.sites" :key="s" scope="col" class="num"><bdi dir="ltr">{{ s }}</bdi> {{ t('analysis.network.alone') }} <span class="rn__unit">%</span></th>
            <th scope="col">{{ t('analysis.network.lowered') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in data.carriers" :key="x.carrier">
            <td>
              <span class="rn__carrier"><span class="rn__sw" :style="{ background: colorOf(x.carrier) }" aria-hidden="true" /><bdi dir="ltr" class="num">{{ ghz(x.frequency_hz) }} GHz</bdi></span>
            </td>
            <td class="num rn__strong">{{ pct(x.network_coverage) ?? '—' }}</td>
            <td v-for="(a, i) in x.sites_alone" :key="i" class="num">{{ pct(a.coverage as number | null) ?? '—' }}</td>
            <td :class="lowered(x).length ? 'rn__warn' : 'rn__quiet'">
              <template v-if="lowered(x).length">
                <span v-for="(y, i) in lowered(x)" :key="i" class="rn__low"><bdi dir="ltr">#{{ y.added_site }} {{ signed(y.change!) }} pt</bdi></span>
              </template>
              <template v-else>{{ t('analysis.network.noneLowered') }}</template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <figure class="rn__fig">
      <figcaption class="rn__cap">{{ t('analysis.network.growth') }}</figcaption>
      <Chart :option="growth" height="240px" export-name="coverage-growth" :label="t('analysis.network.growth')" />
    </figure>
    <template #notes><p>{{ t('analysis.network.note') }}</p></template>
  </AnSection>
</template>

<style scoped>
.rn__scroll {
  overflow-x: auto;
}
.rn__unit {
  font-weight: 500;
}
.rn__carrier {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.rn__sw {
  inline-size: 10px;
  block-size: 10px;
  border-radius: 50%;
}
.rn__strong {
  font-weight: 600;
}
.rn__warn {
  white-space: normal;
  color: rgb(var(--v-theme-warning));
}
.rn__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.rn__low {
  display: inline-block;
  margin-inline-end: 10px;
}
.rn__fig {
  display: grid;
  gap: 4px;
  max-inline-size: 760px;
  margin: 0;
}
.rn__cap {
  font-size: 0.8125rem;
  font-weight: 600;
}
</style>
