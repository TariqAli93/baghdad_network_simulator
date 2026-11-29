<script setup lang="ts">
/**
 * Charts (Apache ECharts, SVG renderer: crisp at any zoom and exportable as SVG and 4× PNG, A14) in Atlas's chart
 * theme (lib/chartTheme.ts, from the design tokens, both themes). Series colours are passed by the caller (scenario
 * colours come from the backend). Axes are never mirrored in right-to-left languages: a CDF reads left to right in
 * Arabic too. `label` is the figure's accessible name.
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

import { themedOption } from '@/lib/chartTheme'
import { toPlain } from '@/lib/plain'

use([SVGRenderer, LineChart, BarChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent, MarkLineComponent, DataZoomComponent])

export type ChartOption = ComposeOption<
  LineSeriesOption | BarSeriesOption | ScatterSeriesOption | GridComponentOption | TooltipComponentOption | LegendComponentOption
>

const props = withDefaults(defineProps<{ option: ChartOption; height?: string; exportName?: string; label?: string }>(), {
  height: '100%',
  exportName: 'figure',
  label: '',
})

const { t } = useI18n()
const theme = useTheme()
const chart = ref<InstanceType<typeof VChart> | null>(null)
const colors = computed(() => theme.current.value.colors as Record<string, string>)

// plain data only: a reactive proxy inside the option breaks ECharts' own clone (src/lib/plain.ts)
const themed = computed<ChartOption>(() => themedOption(toPlain(props.option) as Record<string, unknown>, colors.value) as ChartOption)

function download(kind: 'svg' | 'png'): void {
  const inst = chart.value
  if (!inst) return
  const url = kind === 'svg' ? inst.getDataURL({ type: 'svg' }) : inst.getDataURL({ type: 'png', pixelRatio: 4, backgroundColor: colors.value.surface })
  const a = document.createElement('a')
  a.href = url
  a.download = `${props.exportName}.${kind}`
  a.click()
}
</script>

<template>
  <div class="chart" :style="{ height }" dir="ltr" :role="label ? 'img' : undefined" :aria-label="label || undefined">
    <VChart ref="chart" :option="themed" autoresize class="chart__plot" />
    <v-menu location="bottom end">
      <template #activator="{ props: menu }">
        <button v-bind="menu" type="button" class="at-icon at-icon--sm chart__export" :aria-label="t('common.exportFigure')" :title="t('common.exportFigure')"><Download :size="14" /></button>
      </template>
      <div class="at-pop">
        <v-list density="compact" bg-color="transparent" :aria-label="t('common.exportFigure')">
          <v-list-item title="SVG" @click="download('svg')" />
          <v-list-item title="PNG ×4" @click="download('png')" />
        </v-list>
      </div>
    </v-menu>
  </div>
</template>

<style scoped>
.chart {
  position: relative;
  min-block-size: 0;
}
.chart__plot {
  inline-size: 100%;
  block-size: 100%;
}
.chart__export {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: 0;
  opacity: 0.6;
}
.chart:hover .chart__export,
.chart__export:focus-visible,
.chart__export[aria-expanded='true'] {
  opacity: 1;
}
</style>
