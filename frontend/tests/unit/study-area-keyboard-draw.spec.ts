import { describe, expect, it } from 'vitest'

import { validationInput } from '@/features/study-area/geometry'
import { circleRing, kbdOutline, rectangleRing } from '@/features/study-area/keyboardDraw'

/**
 * Drawing with the keyboard (issue 12): points placed at the map centre become the same outlines a pointer draws, so the
 * backend measures them exactly as drawn ones (a rectangle by its bounds, a circle by its centre and radius, a polygon
 * by its ring).
 */
describe('keyboard drawing', () => {
  it('turns two opposite corners into an axis-aligned rectangle measured by its bounds', () => {
    const ring = rectangleRing([44.41, 33.33], [44.4, 33.32])
    expect(ring).toHaveLength(5)
    expect(ring[0]).toEqual(ring[4])
    const out = kbdOutline('rectangle', [[44.41, 33.33], [44.4, 33.32]], 0)
    expect(out.ok).toBe(true)
    if (!out.ok) return
    expect(out.feature.properties.mode).toBe('rectangle')
    expect(validationInput(out.feature)).toEqual({ kind: 'rectangle', bounds: [44.4, 33.32, 44.41, 33.33] })
  })

  it('refuses corners that do not span both directions', () => {
    expect(kbdOutline('rectangle', [[44.4, 33.3], [44.4, 33.31]], 0)).toEqual({ ok: false, reason: 'needCorners' })
    expect(kbdOutline('rectangle', [[44.4, 33.3]], 0)).toEqual({ ok: false, reason: 'needCorners' })
  })

  it('makes a circle that is measured with exactly its centre and typed radius', () => {
    const centre: [number, number] = [44.4085, 33.328]
    const ring = circleRing(centre, 400)
    expect(ring).toHaveLength(65)
    expect(ring[0]).toEqual(ring[64])
    const out = kbdOutline('circle', [centre], 400)
    expect(out.ok).toBe(true)
    if (!out.ok) return
    const input = validationInput(out.feature) as { kind: string; center: [number, number]; radius_m: number }
    expect(input.kind).toBe('circle')
    expect(input.radius_m).toBeCloseTo(400, 6)
    expect(input.center[0]).toBeCloseTo(centre[0], 7)
    expect(input.center[1]).toBeCloseTo(centre[1], 7)
  })

  it('needs a centre and a positive radius for a circle', () => {
    expect(kbdOutline('circle', [], 400)).toEqual({ ok: false, reason: 'needCentre' })
    expect(kbdOutline('circle', [[44.4, 33.3]], 0)).toEqual({ ok: false, reason: 'needRadius' })
    expect(kbdOutline('circle', [[44.4, 33.3]], Number.NaN)).toEqual({ ok: false, reason: 'needRadius' })
  })

  it('closes a polygon of three or more distinct points and sends it as drawn', () => {
    const pts: [number, number][] = [[44.4, 33.32], [44.41, 33.32], [44.405, 33.33]]
    const out = kbdOutline('polygon', pts, 0)
    expect(out.ok).toBe(true)
    if (!out.ok) return
    const ring = out.feature.geometry.coordinates[0]!
    expect(ring).toHaveLength(4)
    expect(ring[0]).toEqual(ring[3])
    expect(validationInput(out.feature)).toEqual({ type: 'Polygon', coordinates: [ring] })
    // repeated points do not count
    expect(kbdOutline('polygon', [pts[0]!, pts[0]!, pts[1]!], 0)).toEqual({ ok: false, reason: 'needThree' })
  })

  it('keeps coordinates within the drawing tool precision (9 decimals)', () => {
    const ring = circleRing([44.123456789123, 33.987654321987], 123.4)
    for (const [lon, lat] of ring) {
      expect(Number(lon.toFixed(9))).toBe(lon)
      expect(Number(lat.toFixed(9))).toBe(lat)
    }
  })
})
