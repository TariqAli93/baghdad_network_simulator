/**
 * Atlas's ECharts theme (issue 10), built from the theme's token colours: axes, grid, tooltip, legend, axis pointer
 * and every text in the UI font; a recessive grid, an ink crosshair, the tooltip on the raised surface. Series colours
 * are never set here: they are the caller's (the backend's scenario colours, /presentation). Presentation only.
 */
import { fonts } from '@/styles/tokens'

type Colors = Record<string, string>
type Opt = Record<string, unknown>

/** the style every axis gets; the axes stay at the plot's edges (a CDF over −10…50 dB would draw its F axis at 0) */
export function axisStyle(c: Colors): Opt {
  return {
    axisLine: { onZero: false, lineStyle: { color: c['border-strong'] } },
    axisTick: { show: false },
    axisLabel: { color: c['ink-2'], fontFamily: fonts.text, fontSize: 12 },
    nameTextStyle: { color: c['ink-3'], fontFamily: fonts.text, fontSize: 12 },
    splitLine: { lineStyle: { color: c.border, width: 1 } },
    axisPointer: { lineStyle: { color: c.ink, width: 1, type: 'solid' }, label: { backgroundColor: c.ink, color: c.surface, fontFamily: fonts.text } },
  }
}

/** the option every chart starts from (the caller's option is merged over it, its axes over axisStyle) */
export function baseOption(c: Colors): Opt {
  return {
    backgroundColor: 'transparent',
    textStyle: { fontFamily: fonts.text, color: c.ink },
    animationDuration: 200,
    grid: { left: 52, right: 16, top: 34, bottom: 36, containLabel: false },
    tooltip: {
      trigger: 'axis',
      backgroundColor: c['surface-bright'],
      borderColor: c['border-strong'],
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: c.ink, fontFamily: fonts.text, fontSize: 12 },
      // numbers in tooltips read left to right in both languages
      extraCssText: 'border-radius:8px;box-shadow:0 8px 24px -6px rgba(0,0,0,.25);font-variant-numeric:tabular-nums;direction:ltr;',
      axisPointer: { type: 'line', lineStyle: { color: c.ink, width: 1 } },
    },
  }
}

/** the legend at the top end (the y axis names its quantity at the top start; the export button sits in the corner) */
export function legendStyle(c: Colors): Opt {
  return { top: 4, right: 40, textStyle: { color: c['ink-2'], fontFamily: fonts.text, fontSize: 12 }, itemWidth: 16, itemHeight: 2, itemGap: 14, icon: 'rect' }
}

/** the caller's option over the theme: axes merged one by one, the legend over the theme's legend */
export function themedOption(option: Opt, c: Colors): Opt {
  const axis = axisStyle(c)
  const merge = (v: unknown) => (Array.isArray(v) ? v.map((x) => ({ ...axis, ...(x as Opt) })) : { ...axis, ...(v as Opt) })
  return {
    ...baseOption(c),
    ...option,
    // every chart has its legend (as before Atlas); the caller's settings win
    legend: Array.isArray(option.legend) ? option.legend.map((l) => ({ ...legendStyle(c), ...(l as Opt) })) : { ...legendStyle(c), ...((option.legend as Opt | undefined) ?? {}) },
    ...(option.xAxis ? { xAxis: merge(option.xAxis) } : {}),
    ...(option.yAxis ? { yAxis: merge(option.yAxis) } : {}),
  }
}
