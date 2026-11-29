<script setup lang="ts">
/**
 * Direction A's chart frame (issue 10): the production chart (components/Chart.vue: ECharts, SVG renderer, SVG and
 * 4x PNG export, axes never mirrored) copied to theme every part ECharts would otherwise draw with its defaults: axis
 * lines and ticks as hairlines, Plex Mono tick labels in ink-2, axis names in ink-3, solid recessive grid lines, the
 * tooltip as a flat hairline panel with mono values, the axis pointer as a dashed hairline. Series colours are the
 * caller's (the backend's scenario colours); the legend is drawn in HTML by the caller, in text tokens.
 */
import { Download } from '@lucide/vue'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { use, type ComposeOption } from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'
import type { LineSeriesOption } from 'echarts/charts'
import type { GridComponentOption, TooltipComponentOption } from 'echarts/components'
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import { toPlain } from '@/lib/plain'

use([SVGRenderer, LineChart, GridComponent, TooltipComponent])

export type ChartOption = ComposeOption<LineSeriesOption | GridComponentOption | TooltipComponentOption>

const props = withDefaults(defineProps<{ option: ChartOption; exportName?: string }>(), { exportName: 'figure' })
const { t } = useI18n()
const theme = useTheme()
const chart = ref<InstanceType<typeof VChart> | null>(null)
const MONO = "'IBM Plex Mono', ui-monospace, monospace"
const SANS = "'IBM Plex Sans', 'IBM Plex Sans Arabic', system-ui, sans-serif"

const themed = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const axis = {
    axisLine: { lineStyle: { color: c['border-strong'], width: 1 } },
    axisTick: { lineStyle: { color: c['border-strong'] }, length: 3 },
    axisLabel: { color: c['ink-2'], fontFamily: MONO, fontSize: 10.5, margin: 6 },
    nameTextStyle: { color: c['ink-3'], fontFamily: SANS, fontSize: 10.5 },
    splitLine: { lineStyle: { color: c.border, width: 1 } },
    axisPointer: { lineStyle: { color: c['ink-3'], type: 'dashed' as const, width: 1 }, label: { show: false } },
  }
  const o = toPlain(props.option) as Record<string, unknown>
  const merge = (v: unknown) => (Array.isArray(v) ? v.map((x) => ({ ...axis, ...(x as object) })) : { ...axis, ...(v as object) })
  return {
    backgroundColor: 'transparent',
    textStyle: { fontFamily: SANS, color: c.ink },
    animation: false,
    grid: { left: 44, right: 12, top: 18, bottom: 26, containLabel: false },
    tooltip: {
      trigger: 'axis',
      backgroundColor: c['surface-bright'],
      borderColor: c['border-strong'],
      borderWidth: 1,
      padding: [6, 8],
      textStyle: { color: c.ink, fontFamily: MONO, fontSize: 11 },
      extraCssText: 'box-shadow:none;border-radius:2px;',
      axisPointer: { type: 'line', lineStyle: { color: c['ink-3'], type: 'dashed', width: 1 } },
    },
    ...o,
    ...(o.xAxis ? { xAxis: merge(o.xAxis) } : {}),
    ...(o.yAxis ? { yAxis: merge(o.yAxis) } : {}),
  } as ChartOption
})

function download(kind: 'svg' | 'png'): void {
  const inst = chart.value
  if (!inst) return
  const url = kind === 'svg' ? inst.getDataURL({ type: 'svg' }) : inst.getDataURL({ type: 'png', pixelRatio: 4, backgroundColor: (theme.current.value.colors as Record<string, string>).surface })
  const a = document.createElement('a')
  a.href = url
  a.download = `${props.exportName}.${kind}`
  a.click()
}
</script>

<template>
  <div class="ch" dir="ltr">
    <VChart ref="chart" :option="themed" autoresize class="ch__canvas" />
    <v-menu location="bottom end">
      <template #activator="{ props: menu }">
        <button v-bind="menu" type="button" class="ibtn ibtn--sm ch__export" :aria-label="t('common.exportFigure')" :title="t('common.exportFigure')"><Download :size="12" /></button>
      </template>
      <div class="ia pop">
        <button type="button" class="pop__item" @click="download('svg')"><span class="pop__main">SVG</span></button>
        <button type="button" class="pop__item" @click="download('png')"><span class="pop__main">PNG ×4</span></button>
      </div>
    </v-menu>
  </div>
</template>

<style scoped>
.ch {
  position: relative;
  min-block-size: 0;
  block-size: 100%;
}
.ch__canvas {
  inline-size: 100%;
  block-size: 100%;
}
.ch__export {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: 0;
  opacity: 0.55;
}
.ch:hover .ch__export,
.ch__export:focus-visible {
  opacity: 1;
}
</style>
