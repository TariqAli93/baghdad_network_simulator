/**
 * Per-cell inspection of a result grid (deferred-ui-redesign.md §2), display only: what one recorded cell holds. The
 * grid's own encoding is read as the map draws it (features/map/colorize.ts): NaN is an indoor or excluded cell, −∞ a
 * cell without a propagation path, −1 a categorical cell that no site serves. A value is shown in the layer's display
 * unit; nothing is computed from it.
 */
import type { Scale } from '@/features/map/raster'

export type CellReading =
  | { kind: 'outside' }
  | { kind: 'indoor' }
  | { kind: 'noPath' }
  | { kind: 'notServed' }
  | { kind: 'binary'; on: boolean }
  | { kind: 'category'; label: string }
  | { kind: 'value'; text: string; unit: string }

/** one cell's recorded value read with the layer's scale (undefined: the point is outside the grid) */
export function readCell(v: number | undefined, scale: Scale): CellReading {
  if (v === undefined) return { kind: 'outside' }
  if (Number.isNaN(v)) return { kind: 'indoor' }
  if (v === -Infinity) return { kind: 'noPath' }
  if (scale.kind === 'binary') return { kind: 'binary', on: v >= 0.5 }
  if (scale.kind === 'categorical') {
    if (v < 0) return { kind: 'notServed' }
    return { kind: 'category', label: scale.categories.find((c) => c.value === v)?.label ?? String(v) }
  }
  return { kind: 'value', text: (v * scale.scale).toFixed(1).replace('-', '−'), unit: scale.unit }
}
