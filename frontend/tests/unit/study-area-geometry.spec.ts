import { describe, expect, it } from 'vitest'

import { distance } from '@/features/map/geo'
import { geometryBounds, mercatorCentre, openRing, outerRing, rectangleBounds, validationInput, type LonLat } from '@/features/study-area/geometry'

const polygon = (ring: LonLat[], properties: Record<string, unknown> = { mode: 'polygon' }) => ({ geometry: { type: 'Polygon', coordinates: [ring] }, properties })

/** a regular n-gon drawn in Web Mercator around a centre (as Terra Draw's circle mode draws it) */
function mercatorCircle(center: LonLat, radiusM: number, n = 64): LonLat[] {
  const R = 6378137
  const x0 = (center[0] * Math.PI) / 180
  const y0 = Math.log(Math.tan(Math.PI / 4 + (center[1] * Math.PI) / 360))
  const r = radiusM / R / Math.cos((center[1] * Math.PI) / 180) // ground metres → Mercator units at this latitude
  const ring: LonLat[] = []
  for (let i = 0; i < n; i++) {
    const a = (2 * Math.PI * i) / n
    const x = x0 + r * Math.cos(a)
    const y = y0 + r * Math.sin(a)
    ring.push([(x * 180) / Math.PI, ((2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180) / Math.PI])
  }
  ring.push(ring[0]!)
  return ring
}

describe('drawn outlines → geometry validation requests', () => {
  const square: LonLat[] = [[44.40, 33.32], [44.41, 33.32], [44.41, 33.33], [44.40, 33.33], [44.40, 33.32]]

  it('reads the outer ring and drops the closing point', () => {
    expect(outerRing(polygon(square))).toHaveLength(5)
    expect(openRing(square)).toHaveLength(4)
    expect(outerRing({ geometry: { type: 'Point', coordinates: [1, 2] }, properties: {} })).toBeNull()
    expect(outerRing(polygon([[1, 2], [3, 4]] as LonLat[]))).toBeNull()
  })

  it('sends a polygon as its GeoJSON ring, unchanged (validity is judged by the backend)', () => {
    const bowtie: LonLat[] = [[44.40, 33.32], [44.41, 33.33], [44.41, 33.32], [44.40, 33.33], [44.40, 33.32]]
    expect(validationInput(polygon(bowtie))).toEqual({ type: 'Polygon', coordinates: [bowtie] })
  })

  it('sends an axis-aligned rectangle as bounds, and a skewed one as a polygon', () => {
    expect(rectangleBounds(square)).toEqual([44.40, 33.32, 44.41, 33.33])
    expect(validationInput(polygon(square, { mode: 'rectangle' }))).toEqual({ kind: 'rectangle', bounds: [44.40, 33.32, 44.41, 33.33] })
    const skewed: LonLat[] = [[44.40, 33.32], [44.41, 33.321], [44.41, 33.33], [44.40, 33.33], [44.40, 33.32]]
    expect(validationInput(polygon(skewed, { mode: 'rectangle' }))).toEqual({ type: 'Polygon', coordinates: [skewed] })
  })

  it('sends a circle as its centre and the radius Terra Draw recorded', () => {
    const c: LonLat = [44.4085, 33.328]
    const ring = mercatorCircle(c, 400)
    const input = validationInput(polygon(ring, { mode: 'circle', radiusKilometers: 0.4 }))
    expect(input && 'kind' in input && input.kind).toBe('circle')
    if (!input || !('radius_m' in input)) throw new Error('not a circle')
    expect(input.radius_m).toBeCloseTo(400, 6)
    expect(distance(input.center, c)).toBeLessThan(0.01) // centimetres
  })

  it('measures the radius from the vertices when the property is missing', () => {
    const c: LonLat = [44.4085, 33.328]
    const input = validationInput(polygon(mercatorCircle(c, 250), { mode: 'circle' }))
    if (!input || !('radius_m' in input)) throw new Error('not a circle')
    expect(input.radius_m).toBeGreaterThan(249)
    expect(input.radius_m).toBeLessThan(251)
  })

  it('finds the centre of a Mercator circle exactly', () => {
    const c: LonLat = [44.4, 33.3]
    const m = mercatorCentre(mercatorCircle(c, 1000))
    expect(m[0]).toBeCloseTo(c[0], 9)
    expect(m[1]).toBeCloseTo(c[1], 9)
  })

  it('bounds polygons and multipolygons for "show on map"', () => {
    expect(geometryBounds({ type: 'Polygon', coordinates: [square] })).toEqual([44.40, 33.32, 44.41, 33.33])
    expect(geometryBounds({ type: 'MultiPolygon', coordinates: [[square], [[[44.5, 33.5], [44.6, 33.5], [44.6, 33.6], [44.5, 33.5]]]] })).toEqual([44.40, 33.32, 44.6, 33.6])
    expect(geometryBounds(null)).toBeNull()
  })
})
