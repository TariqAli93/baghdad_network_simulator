/**
 * A result grid as a map image: the Float32 cells are coloured in a Web Worker; answers to superseded
 * requests are dropped, and object URLs are revoked when replaced.
 */
import { onBeforeUnmount, ref, toRaw, watch, type Ref } from 'vue'

import type { GridMeta, LayerSpec, Presentation } from '@/api/generated/model'
import { perfMark } from '@/lib/perf'

import type { ColorizeRequest } from './colorize'

export interface RasterInput {
  meta: GridMeta
  values: Float32Array
}

export interface Scale {
  kind: 'seq' | 'binary' | 'categorical'
  vmin: number
  vmax: number
  /** display multiplier (Mbit/s for rates) */
  scale: number
  unit: string
  lut: string[]
  categories: { value: number; label: string; color: string }[]
}

export function scaleFor(layer: LayerSpec | undefined, meta: GridMeta, p: Presentation, mode: 'fixed' | 'run' = 'fixed'): Scale {
  const lut = p.colormaps.sequential
  const scale = layer?.display_scale ?? 1
  const unit = layer?.unit ?? meta.unit
  if (layer?.kind === 'site' || meta.index_labels) {
    const labels = meta.index_labels ?? []
    return {
      kind: 'categorical',
      vmin: 0,
      vmax: Math.max(0, labels.length - 1),
      scale: 1,
      unit: '',
      lut,
      categories: labels.map((label, i) => ({ value: i, label, color: p.site_colors[i % p.site_colors.length]! })),
    }
  }
  if (layer?.kind === 'binary') {
    return { kind: 'binary', vmin: 0, vmax: 1, scale: 1, unit: '', lut: [lut[24]!, lut[lut.length - 1]!], categories: [] }
  }
  const recorded = meta.value_range ? [meta.value_range.min, meta.value_range.max] : null
  const range = (mode === 'run' && recorded) || layer?.default_range || (recorded ? [Math.min(0, recorded[0]!), recorded[1]!] : [0, 1])
  return { kind: 'seq', vmin: range[0]!, vmax: range[1]!, scale, unit, lut, categories: [] }
}

export function useRasterImage(input: Ref<RasterInput | null>, scale: Ref<Scale | null>, noPath: Ref<string>, opacity: Ref<number>) {
  const url = ref<string | null>(null)
  const clamped = ref({ low: 0, high: 0 })
  const error = ref<string | null>(null)
  const worker = new Worker(new URL('../../workers/raster.worker.ts', import.meta.url), { type: 'module' })
  let seq = 0

  worker.onmessage = (e: MessageEvent<{ id: number; blob?: Blob; error?: string; clampedLow?: number; clampedHigh?: number; colorMs?: number; encodeMs?: number }>) => {
    perfMark('raster-image', { id: e.data.id, current: e.data.id === seq, colorMs: e.data.colorMs, encodeMs: e.data.encodeMs })
    if (e.data.id !== seq) return
    if (e.data.error || !e.data.blob) {
      error.value = e.data.error ?? 'no image'
      return
    }
    error.value = null
    if (url.value) URL.revokeObjectURL(url.value)
    url.value = URL.createObjectURL(e.data.blob)
    clamped.value = { low: e.data.clampedLow ?? 0, high: e.data.clampedHigh ?? 0 }
  }

  watch(
    [input, scale, noPath, opacity],
    () => {
      const i = input.value
      const s = scale.value
      seq++
      if (!i || !s) {
        if (url.value) URL.revokeObjectURL(url.value)
        url.value = null
        return
      }
      const [ny, nx] = i.meta.shape as [number, number]
      const req: ColorizeRequest = {
        values: toRaw(i.values),
        nx,
        ny,
        lut: [...toRaw(s.lut)],
        vmin: s.vmin,
        vmax: s.vmax,
        categories: s.kind === 'categorical' ? Object.fromEntries(s.categories.map((c) => [c.value, c.color])) : null,
        noPath: noPath.value,
        opacity: opacity.value,
      }
      perfMark('raster-post', { id: seq, cells: nx * ny })
      worker.postMessage({ id: seq, req })
    },
    { immediate: true },
  )

  onBeforeUnmount(() => {
    worker.terminate()
    if (url.value) URL.revokeObjectURL(url.value)
  })

  return { url, clamped, error }
}
