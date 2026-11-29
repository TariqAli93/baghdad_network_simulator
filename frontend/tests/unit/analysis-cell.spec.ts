/**
 * Per-cell inspection of a result grid (deferred-ui-redesign §2: "per-cell inspection"), display only: what one
 * recorded cell holds — an indoor or excluded cell (NaN), a cell without a propagation path (−∞), a categorical cell
 * not served (−1), or the recorded value in the layer's display unit. Nothing is computed from the value.
 */
import { describe, expect, it } from 'vitest'

import { readCell } from '@/features/analysis/cell'
import type { Scale } from '@/features/map/raster'

const seq: Scale = { kind: 'seq', vmin: -10, vmax: 40, scale: 1, unit: 'dB', lut: [], categories: [] }
const rate: Scale = { kind: 'seq', vmin: 0, vmax: 1e9, scale: 1e-6, unit: 'Mbit/s', lut: [], categories: [] }
const binary: Scale = { kind: 'binary', vmin: 0, vmax: 1, scale: 1, unit: '', lut: [], categories: [] }
const sites: Scale = { kind: 'categorical', vmin: 0, vmax: 1, scale: 1, unit: '', lut: [], categories: [{ value: 0, label: 'site-001', color: '#000' }, { value: 1, label: 'site-004', color: '#111' }] }

describe('readCell', () => {
  it('names an indoor or excluded cell and a cell outside the grid', () => {
    expect(readCell(Number.NaN, seq)).toEqual({ kind: 'indoor' })
    expect(readCell(undefined, seq)).toEqual({ kind: 'outside' })
  })

  it('names a cell without a propagation path', () => {
    expect(readCell(-Infinity, seq)).toEqual({ kind: 'noPath' })
  })

  it('shows the recorded value in the display unit with the minus sign', () => {
    expect(readCell(-3.24, seq)).toEqual({ kind: 'value', text: '−3.2', unit: 'dB' })
    expect(readCell(157_400_000, rate)).toEqual({ kind: 'value', text: '157.4', unit: 'Mbit/s' })
  })

  it('reads a binary layer as on or off, never as a number', () => {
    expect(readCell(1, binary)).toEqual({ kind: 'binary', on: true })
    expect(readCell(0, binary)).toEqual({ kind: 'binary', on: false })
  })

  it('reads a categorical layer by its recorded label; −1 is not served', () => {
    expect(readCell(1, sites)).toEqual({ kind: 'category', label: 'site-004' })
    expect(readCell(-1, sites)).toEqual({ kind: 'notServed' })
    expect(readCell(7, sites)).toEqual({ kind: 'category', label: '7' })
  })
})
