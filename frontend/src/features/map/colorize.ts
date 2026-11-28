/**
 * Colouring of a result grid for display (runs in a Web Worker). Display only: the values are the run's
 * recorded Float32 cells; nothing here computes a scientific quantity.
 *
 * Grid rows arrive south → north (the run arrays are [y, x] with y ascending); an image is drawn north → south,
 * so rows are flipped. NaN (indoor / excluded) is transparent; −∞ (no path) gets the "no path" colour; values
 * outside [vmin, vmax] are clamped to the end colours (the legend says so).
 */

export interface ColorizeRequest {
  values: Float32Array
  nx: number
  ny: number
  /** 256 RGB colours, "#rrggbb" */
  lut: string[]
  vmin: number
  vmax: number
  /** categorical layers (serving station): value → colour; −1 = not served */
  categories?: Record<string, string> | null
  noPath: string
  opacity: number
}

export interface ColorizeResult {
  rgba: Uint8ClampedArray
  width: number
  height: number
  clampedLow: number
  clampedHigh: number
}

function rgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]
}

export function colorize(req: ColorizeRequest): ColorizeResult {
  const { values, nx, ny, vmin, vmax } = req
  const lut = req.lut.map(rgb)
  const noPath = rgb(req.noPath)
  const alpha = Math.round(255 * Math.min(1, Math.max(0, req.opacity)))
  const cats = req.categories ? new Map(Object.entries(req.categories).map(([k, v]) => [Number(k), rgb(v)])) : null
  const out = new Uint8ClampedArray(nx * ny * 4)
  const span = vmax - vmin || 1
  let low = 0
  let high = 0
  for (let row = 0; row < ny; row++) {
    const src = row * nx
    const dst = (ny - 1 - row) * nx // north at the top
    for (let col = 0; col < nx; col++) {
      const v = values[src + col]!
      const o = (dst + col) * 4
      let c: [number, number, number] | undefined
      if (Number.isNaN(v)) continue // transparent
      if (v === -Infinity) c = noPath
      else if (cats) {
        if (v < 0) continue // not served: transparent
        c = cats.get(v) ?? noPath
      } else {
        let t = (v - vmin) / span
        if (t < 0) {
          t = 0
          low++
        } else if (t > 1) {
          t = 1
          high++
        }
        c = lut[Math.min(lut.length - 1, Math.round(t * (lut.length - 1)))]
      }
      if (!c) continue
      out[o] = c[0]
      out[o + 1] = c[1]
      out[o + 2] = c[2]
      out[o + 3] = alpha
    }
  }
  return { rgba: out, width: nx, height: ny, clampedLow: low, clampedHigh: high }
}
