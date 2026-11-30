/**
 * Drawing an outline without a pointer (issue 12): the map is moved with the keyboard and points are placed at its
 * centre. The points become the same outline a pointer draws with Terra Draw (a polygon ring, a rectangle by two
 * opposite corners, a circle drawn regular in Web Mercator with its radius recorded), so the backend measures it
 * exactly like a drawn one (geometry.ts: validationInput). Pure; tested in tests/unit/study-area-keyboard-draw.spec.ts.
 */
import type { DrawKind, DrawnFeature, LonLat } from '@/features/study-area/geometry'

/** Terra Draw stores at most nine decimals (coordinatePrecision in draw.ts) */
const round = (v: number): number => Number(v.toFixed(9))
const point = (p: LonLat): LonLat => [round(p[0]), round(p[1])]

/** the closed ring of the axis-aligned rectangle with two opposite corners */
export function rectangleRing(a: LonLat, b: LonLat): LonLat[] {
  const [w, e] = [Math.min(a[0], b[0]), Math.max(a[0], b[0])]
  const [s, n] = [Math.min(a[1], b[1]), Math.max(a[1], b[1])]
  return [point([w, s]), point([e, s]), point([e, n]), point([w, n]), point([w, s])]
}

const R = 6378137 // Web Mercator sphere radius (m)
const toX = (lon: number) => (R * lon * Math.PI) / 180
const toY = (lat: number) => R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const toLon = (x: number) => (x / R) * (180 / Math.PI)
const toLat = (y: number) => (2 * Math.atan(Math.exp(y / R)) - Math.PI / 2) * (180 / Math.PI)

/**
 * A circle of `radius_m` metres on the ground around `centre`, regular in Web Mercator as Terra Draw draws it: the
 * ground radius is scaled by 1 / cos(latitude) on the projected plane. `segments` vertices, closed.
 */
export function circleRing(centre: LonLat, radius_m: number, segments = 64): LonLat[] {
  const x0 = toX(centre[0])
  const y0 = toY(centre[1])
  const r = radius_m / Math.cos((centre[1] * Math.PI) / 180)
  const ring: LonLat[] = []
  for (let i = 0; i < segments; i++) {
    const a = (2 * Math.PI * i) / segments
    ring.push(point([toLon(x0 + r * Math.cos(a)), toLat(y0 + r * Math.sin(a))]))
  }
  ring.push(ring[0]!)
  return ring
}

export type KbdRefusal = 'needThree' | 'needCorners' | 'needCentre' | 'needRadius'

export interface KbdFeature extends DrawnFeature {
  type: 'Feature'
  geometry: { type: 'Polygon'; coordinates: LonLat[][] }
  properties: { mode: DrawKind; radiusKilometers?: number }
}

/** the outline the placed points describe, or why there is none yet (the interface says what to place next) */
export function kbdOutline(kind: DrawKind, points: readonly LonLat[], radius_m: number): { ok: true; feature: KbdFeature } | { ok: false; reason: KbdRefusal } {
  if (kind === 'circle') {
    const c = points[points.length - 1]
    if (!c) return { ok: false, reason: 'needCentre' }
    if (!(Number.isFinite(radius_m) && radius_m > 0)) return { ok: false, reason: 'needRadius' }
    return { ok: true, feature: feature('circle', circleRing(c, radius_m), { radiusKilometers: radius_m / 1000 }) }
  }
  if (kind === 'rectangle') {
    const [a, b] = points
    if (!a || !b || a[0] === b[0] || a[1] === b[1]) return { ok: false, reason: 'needCorners' }
    return { ok: true, feature: feature('rectangle', rectangleRing(a, b)) }
  }
  const distinct: LonLat[] = []
  for (const p of points.map(point)) if (!distinct.some((q) => q[0] === p[0] && q[1] === p[1])) distinct.push(p)
  if (distinct.length < 3) return { ok: false, reason: 'needThree' }
  return { ok: true, feature: feature('polygon', [...distinct, distinct[0]!]) }
}

function feature(mode: DrawKind, ring: LonLat[], extra: { radiusKilometers?: number } = {}): KbdFeature {
  return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [ring] }, properties: { mode, ...extra } }
}
