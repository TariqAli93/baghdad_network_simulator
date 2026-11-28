import { describe, expect, it } from 'vitest'

import { colorize } from '@/features/map/colorize'

const lut = Array.from({ length: 256 }, (_, i) => `#${i.toString(16).padStart(2, '0').repeat(3)}`)

describe('colorize', () => {
  it('flips rows so the northern row is drawn first', () => {
    // 2 x 2 grid, row 0 = south
    const values = new Float32Array([0, 0, 1, 1])
    const r = colorize({ values, nx: 2, ny: 2, lut, vmin: 0, vmax: 1, noPath: '#ff0000', opacity: 1 })
    expect(Array.from(r.rgba.slice(0, 4))).toEqual([255, 255, 255, 255]) // north row (value 1) on top
    expect(Array.from(r.rgba.slice(8, 12))).toEqual([0, 0, 0, 255])
  })

  it('keeps NaN transparent, paints -Infinity as no path and counts clamped cells', () => {
    const values = new Float32Array([Number.NaN, -Infinity, -5, 7])
    const r = colorize({ values, nx: 4, ny: 1, lut, vmin: 0, vmax: 1, noPath: '#ff0000', opacity: 0.5 })
    expect(r.rgba[3]).toBe(0)
    expect(Array.from(r.rgba.slice(4, 8))).toEqual([255, 0, 0, 128])
    expect(r.clampedLow).toBe(1)
    expect(r.clampedHigh).toBe(1)
  })

  it('colours categories and leaves unserved cells transparent', () => {
    const values = new Float32Array([0, 1, -1])
    const r = colorize({ values, nx: 3, ny: 1, lut, vmin: 0, vmax: 1, noPath: '#000000', opacity: 1, categories: { 0: '#112233', 1: '#445566' } })
    expect(Array.from(r.rgba.slice(0, 3))).toEqual([0x11, 0x22, 0x33])
    expect(Array.from(r.rgba.slice(4, 7))).toEqual([0x44, 0x55, 0x66])
    expect(r.rgba[11]).toBe(0)
  })
})
