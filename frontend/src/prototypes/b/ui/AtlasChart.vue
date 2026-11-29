<script setup lang="ts">
/**
 * Atlas's chart: the production Chart (components/Chart.vue: ECharts, SVG renderer, SVG / 4× PNG export) with the
 * whole ECharts theme taken from the direction's tokens (issue 10): axes, grid, tooltip, legend, axis pointer and
 * text in the UI font; recessive grid, ink crosshair, tooltip on the raised surface. Series colours stay the
 * caller's (the backend's scenario colours). Axes are never mirrored: a CDF reads left to right in Arabic too.
 */
import { Download } from '@lucide/vue'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { SVGRenderer } from 'echarts/renderers'
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import type { ChartOption } from '@/components/Chart.vue'
import { toPlain } from '@/lib/plain'

import { atlasFonts } from '../tokens'

use([SVGRenderer, LineChart, GridComponent, TooltipComponent, LegendComponent])

const props = withDefaults(defineProps<{ option: ChartOption; height?: string; exportName?: string; label?: string }>(), { height: '100%', exportName: 'figure', label: '' })
const { t } = useI18n()
const theme = useTheme()
const chart = ref<InstanceType<typeof VChart> | null>(null)

const themed = computed<ChartOption>(() => {
  const c = theme.current.value.colors as Record<string, string>
  const font = atlasFonts.text
  const axis = {
    // the axes stay at the plot's edges (a CDF over −10…50 dB would otherwise draw its F axis at 0 dB)
    axisLine: { onZero: false, lineStyle: { color: c['border-strong'] } },
    axisTick: { show: false },
    axisLabel: { color: c['ink-2'], fontFamily: font, fontSize: 12 },
    nameTextStyle: { color: c['ink-3'], fontFamily: font, fontSize: 12 },
    splitLine: { lineStyle: { color: c.border, width: 1 } },
    axisPointer: { lineStyle: { color: c.ink, width: 1, type: 'solid' as const }, label: { backgroundColor: c.ink, color: c.surface, fontFamily: font } },
  }
  const o = toPlain(props.option) as Record<string, unknown>
  const merge = (v: unknown) => (Array.isArray(v) ? v.map((x) => ({ ...axis, ...(x as object) })) : { ...axis, ...(v as object) })
  return {
    backgroundColor: 'transparent',
    textStyle: { fontFamily: font, color: c.ink },
    animationDuration: 200,
    grid: { left: 48, right: 16, top: 34, bottom: 30, containLabel: false },
    tooltip: {
      trigger: 'axis',
      backgroundColor: c['surface-bright'],
      borderColor: c['border-strong'],
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: c.ink, fontFamily: font, fontSize: 12 },
      extraCssText: `border-radius:8px;box-shadow:0 8px 24px -6px rgba(0,0,0,.25);font-variant-numeric:tabular-nums;direction:ltr;`,
      axisPointer: { type: 'line', lineStyle: { color: c.ink, width: 1 } },
    },
    ...o,
    // the legend at the top end (the F axis names its quantity at the top start; the export button sits at the corner)
    legend: { top: 4, right: 40, textStyle: { color: c['ink-2'], fontFamily: font, fontSize: 12 }, itemWidth: 16, itemHeight: 2, itemGap: 14, icon: 'rect', ...((o.legend as object | undefined) ?? {}) },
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
  <div class="ac" :style="{ height }" dir="ltr" role="img" :aria-label="label">
    <VChart ref="chart" :option="themed" autoresize class="ac__chart" />
    <v-menu location="bottom end">
      <template #activator="{ props: menu }">
        <button v-bind="menu" type="button" class="ac__export" :aria-label="t('common.exportFigure')" :title="t('common.exportFigure')"><Download :size="14" /></button>
      </template>
      <div class="b-pop">
        <v-list density="compact" bg-color="transparent">
          <v-list-item title="SVG" @click="download('svg')" />
          <v-list-item title="PNG ×4" @click="download('png')" />
        </v-list>
      </div>
    </v-menu>
  </div>
</template>

<style scoped>
.ac {
  position: relative;
  min-block-size: 0;
}
.ac__chart {
  inline-size: 100%;
  block-size: 100%;
}
.ac__export {
  position: absolute;
  inset-block-start: 0;
  inset-inline-end: 0;
  display: grid;
  place-items: center;
  inline-size: 28px;
  block-size: 28px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.ac__export:hover {
  background: rgba(var(--v-theme-ink), 0.06);
  color: rgb(var(--v-theme-ink));
}
</style>
