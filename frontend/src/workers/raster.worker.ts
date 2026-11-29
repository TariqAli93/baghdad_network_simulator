/// <reference lib="webworker" />
/**
 * Result-grid colouring off the main thread: Float32 cells in, a PNG blob out (for a MapLibre image source).
 * Each message carries an id; the main thread ignores answers to superseded requests.
 */
import { colorize, type ColorizeRequest } from '@/features/map/colorize'

declare const self: DedicatedWorkerGlobalScope

self.onmessage = async (e: MessageEvent<{ id: number; req: ColorizeRequest }>) => {
  const { id, req } = e.data
  try {
    const t0 = performance.now()
    const res = colorize(req)
    const t1 = performance.now()
    const canvas = new OffscreenCanvas(res.width, res.height)
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('no 2D context')
    ctx.putImageData(new ImageData(res.rgba as Uint8ClampedArray<ArrayBuffer>, res.width, res.height), 0, 0)
    const blob = await canvas.convertToBlob({ type: 'image/png' })
    // the two stage times are for the performance suite (display timing, not a result)
    self.postMessage({ id, blob, clampedLow: res.clampedLow, clampedHigh: res.clampedHigh, colorMs: t1 - t0, encodeMs: performance.now() - t1 })
  } catch (err) {
    self.postMessage({ id, error: String(err) })
  }
}
