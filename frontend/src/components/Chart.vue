<script setup lang="ts">
/**
 * Charts (Apache ECharts, SVG renderer: crisp at any zoom and exportable as SVG and high-resolution PNG, A14).
 * Theme from the design tokens; series colours are passed by the caller (scenario colours come from the
 * backend). Axes are never mirrored in right-to-left languages: a CDF reads left to right in Arabic too.
 */
import { Download } from '@lucide/vue'
import { BarChart, LineChart, ScatterChart } from 'echarts/charts'
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
} from 'echarts/components'
import { use, type ComposeOption } from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'
import type { BarSeriesOption, LineSeriesOption, ScatterSeriesOption } from 'echarts/charts'
import type { GridComponentOption, LegendComponentOption, TooltipComponentOption } from 'echarts/components'
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { toPlain } from '@/lib/plain'

use([SVGRenderer, LineChart, BarChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, MarkLineComponent, DataZoomComponent])

export type ChartOption = ComposeOption<
  LineSeriesOption | BarSeriesOption | ScatterSeriesOption | GridComponentOption | TooltipComponentOption | LegendComponentOption
>

const props = withDefaults(defineProps<{ option: ChartOption; height?: string; exportName?: string }>(), {
  height: '100%',
  exportName: 'figure',
})

const { t } = useI18n()
const theme = useTheme()
const chart = ref<InstanceType<typeof VChart> | null>(null)

const themed = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const axis = {
    axisLine: { lineStyle: { color: c['border-strong'] } },
    axisTick: { lineStyle: { color: c['border-strong'] } },
    axisLabel: { color: c['ink-2'], fontFamily: 'IBM Plex Sans, IBM Plex Sans Arabic, sans-serif', fontSize: 11 },
    nameTextStyle: { color: c['ink-2'], fontSize: 11 },
    splitLine: { lineStyle: { color: c.border, type: 'dashed' as const } },
  }
  // plain data only: a reactive proxy inside the option breaks ECharts' own clone (src/lib/plain.ts)
  const o = toPlain(props.option) as Record<string, unknown>
  const merge = (v: unknown) => (Array.isArray(v) ? v.map((x) => ({ ...axis, ...(x as object) })) : { ...axis, ...(v as object) })
  return {
    backgroundColor: 'transparent',
    textStyle: { fontFamily: 'IBM Plex Sans, IBM Plex Sans Arabic, sans-serif', color: c.ink },
    animationDuration: 250,
    grid: { left: 52, right: 16, top: 28, bottom: 40, containLabel: false },
    tooltip: { trigger: 'axis', backgroundColor: c.surface, borderColor: c.border, textStyle: { color: c.ink, fontSize: 11 } },
    legend: { top: 0, textStyle: { color: c['ink-2'], fontSize: 11 }, itemWidth: 14, itemHeight: 3, icon: 'rect' },
    ...o,
    ...(o.xAxis ? { xAxis: merge(o.xAxis) } : {}),
    ...(o.yAxis ? { yAxis: merge(o.yAxis) } : {}),
  } as ChartOption
})

function download(kind: 'svg' | 'png'): void {
  const inst = chart.value
  if (!inst) return
  const url = kind === 'svg' ? inst.getDataURL({ type: 'svg' }) : inst.getDataURL({ type: 'png', pixelRatio: 4, backgroundColor: '#ffffff' })
  const a = document.createElement('a')
  a.href = url
  a.download = `${props.exportName}.${kind}`
  a.click()
}
</script>

<template>
  <div class="chart tw:relative tw:min-h-0" :style="{ height }" dir="ltr">
    <VChart ref="chart" :option="themed" autoresize class="tw:h-full tw:w-full" />
    <v-menu location="bottom end">
      <template #activator="{ props: menu }">
        <v-btn v-bind="menu" icon size="x-small" variant="text" class="chart__export" :aria-label="t('common.exportFigure')" :title="t('common.exportFigure')"><Download :size="13" /></v-btn>
      </template>
      <v-list density="compact" class="tw:border tw:border-line">
        <v-list-item title="SVG" @click="download('svg')" />
        <v-list-item title="PNG ×4" @click="download('png')" />
      </v-list>
    </v-menu>
  </div>
</template>

<style scoped>
.chart__export {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: 0;
  opacity: 0.5;
}
.chart:hover .chart__export {
  opacity: 1;
}
</style>
