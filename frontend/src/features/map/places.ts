/** Named settlement points from the loaded basemap tiles, never a fabricated reverse-geocoding result. */
import type { Map as MlMap, LayerSpecification, VectorSourceSpecification } from 'maplibre-gl'
import type { Palette } from '@/styles/tokens'
import { distance } from '@/features/map/geo'

export const WORLD_SOURCE = 'world-basemap'
// OpenFreeMap documents the equivalent backup_planet route for browsers that block /planet.
export const WORLD_TILES = [
  'https://tiles.openfreemap.org/backup_planet/latest/{z}/{x}/{y}.pbf',
  'https://tiles.openfreemap.org/planet/latest/{z}/{x}/{y}.pbf',
] as const
export type WorldMapStatus = 'off' | 'loading' | 'retrying' | 'ready' | 'error'

/** Explicit tile templates avoid a separate remote TileJSON request and keep requests on the CSP-allowed host.
 * OpenMapTiles stores detail through z14; MapLibre overzooms it for street-level area selection.
 */
export function worldSource(attempt: number): VectorSourceSpecification {
  return { type: 'vector', tiles: [WORLD_TILES[attempt] ?? WORLD_TILES[0]],
    minzoom: 0, maxzoom: 14, attribution: WORLD_ATTRIBUTION }
}
export const WORLD_ATTRIBUTION = 'OpenFreeMap · OpenMapTiles · © OpenStreetMap contributors (ODbL)'

export interface Place {
  name: string
  point: [number, number]
  kind: string
}

export function namedPlaces(map: MlMap, online: boolean, lang: string): Place[] {
  const source = online ? WORLD_SOURCE : 'basemap'
  if (!map.getSource(source)) return []
  const out = new Map<string, Place>()
  try {
    for (const feature of map.querySourceFeatures(source, { sourceLayer: online ? 'place' : 'places' })) {
      if (feature.geometry.type !== 'Point') continue
      const p = feature.properties ?? {}
      const name = p[`name:${lang}`] ?? p[`name_${lang}`] ?? p.name ?? p['name:latin']
      const [lon, lat] = feature.geometry.coordinates
      if (typeof name !== 'string' || !name.trim() || !Number.isFinite(lon) || !Number.isFinite(lat)) continue
      const kind = String(p.class ?? p.kind ?? '')
      const point: [number, number] = [lon!, lat!]
      const label = name.trim().slice(0, 180)
      out.set(`${label}:${lon!.toFixed(5)}:${lat!.toFixed(5)}`, { name: label, point, kind })
    }
  } catch { /* map source is not ready; retry when tiles settle */ }
  return [...out.values()]
}

export function placeName(places: Place[], bounds: [number, number, number, number]): string | null {
  const [w, s, e, n] = bounds
  const centre: [number, number] = [(w + e) / 2, (s + n) / 2]
  const candidates = places.filter(({ point: [x, y], kind }) => x >= w && x <= e && y >= s && y <= n &&
    !['country', 'continent', 'state', 'province'].includes(kind))
  return candidates.sort((a, b) => distance(centre, a.point) - distance(centre, b.point))[0]?.name ?? null
}

/** A human label never becomes an unsafe path. IDs are independent, unique and immutable. */
export function areaKey(name: string, suffix: string): string {
  const base = name.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 34)
  return `${/^[a-z]/.test(base) ? base : 'area'}_${suffix}`
}

export function worldLayers(p: Palette): LayerSpecification[] {
  const fill = (id: string, layer: string, color: string) => ({ id, type: 'fill', source: WORLD_SOURCE, 'source-layer': layer, paint: { 'fill-color': color } })
  const line = (id: string, layer: string, color: string, width: number) => ({ id, type: 'line', source: WORLD_SOURCE, 'source-layer': layer, paint: { 'line-color': color, 'line-width': width } })
  return [
    fill('world-park', 'park', p['map-area'] ?? '#ccd9c3'),
    fill('world-water', 'water', p.info ?? '#a5c6df'),
    line('world-waterway', 'waterway', p.info ?? '#a5c6df', 1),
    line('world-boundaries', 'boundary', p['ink-3'] ?? '#aaa', 0.7),
    line('world-roads', 'transportation', p['ink-3'] ?? '#aaa', 1.5),
    fill('world-buildings', 'building', p['map-building'] ?? '#ccc'),
    { id: 'world-places', type: 'circle', source: WORLD_SOURCE, 'source-layer': 'place', paint: { 'circle-radius': 2, 'circle-color': p.ink ?? '#222', 'circle-opacity': 0.65 } },
  ] as LayerSpecification[]
}
