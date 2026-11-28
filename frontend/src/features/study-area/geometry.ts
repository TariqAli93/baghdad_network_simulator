/**
 * Drawn study-area outlines → the request of POST /api/v1/geometry/validate. Measuring (area, perimeter,
 * validity, the 64-gon of a circle) is the backend's job, in UTM; this module only describes what was drawn:
 * a polygon's ring, a rectangle's bounds, a circle's centre and radius.
 */
import type { CircleInput, PolygonInput, RectangleInput } from '@/api/generated/model'
import { distance } from '@/features/map/geo'

export type DrawKind = 'polygon' | 'rectangle' | 'circle'
export type ValidationInput = PolygonInput | CircleInput | RectangleInput
export type LonLat = [number, number]

/** a Terra Draw feature, as far as this module reads it */
export interface DrawnFeature {
  geometry: { type: string; coordinates?: unknown }
  properties: Record<string, unknown>
}

function isLonLat(p: unknown): p is LonLat {
  return Array.isArray(p) && p.length >= 2 && typeof p[0] === 'number' && typeof p[1] === 'number' && Number.isFinite(p[0]) && Number.isFinite(p[1])
}

/** the outer ring of a polygon feature (closed, as GeoJSON stores it) */
export function outerRing(feature: DrawnFeature): LonLat[] | null {
  if (feature.geometry.type !== 'Polygon' || !Array.isArray(feature.geometry.coordinates)) return null
  const ring: unknown = feature.geometry.coordinates[0]
  if (!Array.isArray(ring) || ring.length < 4 || !ring.every(isLonLat)) return null
  return ring.map((p) => [p[0], p[1]] as LonLat)
}

/** the vertices of a closed ring without the repeated closing point */
export function openRing(ring: LonLat[]): LonLat[] {
  const first = ring[0]
  const last = ring[ring.length - 1]
  return first && last && first[0] === last[0] && first[1] === last[1] ? ring.slice(0, -1) : ring
}

/**
 * Centre of a circle drawn in Web Mercator (Terra Draw's default projection): the mean of its vertices in
 * Mercator coordinates, where the drawn polygon is regular.
 */
export function mercatorCentre(ring: LonLat[]): LonLat {
  const pts = openRing(ring)
  let x = 0
  let y = 0
  for (const [lon, lat] of pts) {
    x += lon
    y += Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
  }
  x /= pts.length
  y /= pts.length
  return [x, ((2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180) / Math.PI]
}

/** bounds [west, south, east, north] when the ring is an axis-aligned rectangle, else null */
export function rectangleBounds(ring: LonLat[]): [number, number, number, number] | null {
  const pts = openRing(ring)
  if (pts.length !== 4) return null
  const lons = [...new Set(pts.map((p) => p[0]))]
  const lats = [...new Set(pts.map((p) => p[1]))]
  if (lons.length !== 2 || lats.length !== 2) return null
  return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)]
}

export function drawKind(feature: DrawnFeature): DrawKind {
  const mode = feature.properties.mode
  return mode === 'circle' || mode === 'rectangle' ? mode : 'polygon'
}

/**
 * The validation request for a drawn feature: circles as centre and radius (the backend builds the 64-gon in
 * UTM, spec §3.4), axis-aligned rectangles as bounds, anything else as its GeoJSON polygon.
 */
export function validationInput(feature: DrawnFeature): ValidationInput | null {
  const ring = outerRing(feature)
  if (!ring) return null
  const kind = drawKind(feature)
  if (kind === 'circle') {
    const center = mercatorCentre(ring)
    const km = feature.properties.radiusKilometers
    const pts = openRing(ring)
    const radius = typeof km === 'number' && Number.isFinite(km) && km > 0 ? km * 1000 : pts.reduce((s, p) => s + distance(center, p), 0) / pts.length
    return { kind: 'circle', center, radius_m: radius }
  }
  if (kind === 'rectangle') {
    const bounds = rectangleBounds(ring)
    if (bounds) return { kind: 'rectangle', bounds }
  }
  return { type: 'Polygon', coordinates: [ring] }
}

/** [west, south, east, north] of a GeoJSON Polygon or MultiPolygon geometry */
export function geometryBounds(geometry: { type?: unknown; coordinates?: unknown } | null | undefined): [number, number, number, number] | null {
  if (!geometry || !Array.isArray(geometry.coordinates)) return null
  const rings: unknown[] = geometry.type === 'MultiPolygon' ? (geometry.coordinates as unknown[]).flat() : geometry.type === 'Polygon' ? geometry.coordinates : []
  let w = Infinity
  let s = Infinity
  let e = -Infinity
  let n = -Infinity
  for (const ring of rings) {
    if (!Array.isArray(ring)) continue
    for (const p of ring) {
      if (!isLonLat(p)) continue
      w = Math.min(w, p[0])
      e = Math.max(e, p[0])
      s = Math.min(s, p[1])
      n = Math.max(n, p[1])
    }
  }
  return Number.isFinite(w) ? [w, s, e, n] : null
}
