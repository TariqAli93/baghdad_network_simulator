/**
 * The offline basemap: the studio's own PMTiles archive (listed by GET /api/v1/tiles, read by HTTP ranges from
 * the same origin at /tiles/<name>.pmtiles through the pmtiles protocol), drawn with the Protomaps vector schema.
 *
 * - No label or symbol layers (no glyphs, no sprites; labels come in Phase 7) and no basemap buildings: the
 *   study area's own footprints are the map's authoritative buildings.
 * - Colours come from the design tokens (map-background as the ground, muted roads and water), so the basemap
 *   sits quietly below buildings and result rasters in both themes.
 * - Nothing is fetched from the internet: the archive URL must be a same-origin /tiles/ path.
 */
import { layers, namedFlavor, type Flavor } from '@protomaps/basemaps'
import * as maplibregl from 'maplibre-gl'
import type { LayerSpecification } from 'maplibre-gl'
import { Protocol } from 'pmtiles'

import type { TileArchive } from '@/api/generated/model'
import type { Palette } from '@/styles/tokens'

export const BASEMAP_SOURCE = 'basemap'
export const BASEMAP_PREFIX = 'basemap-'
/** the Protomaps tile schema major version the style package (@protomaps/basemaps 5) draws */
export const SCHEMA_MAJOR = '4'

let protocol: Protocol | null = null

/** registers the pmtiles:// protocol with MapLibre once per page */
export function registerPmtiles(): void {
  if (protocol) return
  protocol = new Protocol()
  maplibregl.addProtocol('pmtiles', protocol.tile)
}

/** the archive to draw: a valid Protomaps vector basemap of the supported schema, served from this origin */
export function pickBasemap(archives: readonly TileArchive[] | undefined): TileArchive | null {
  return (
    (archives ?? []).find(
      (a) =>
        a.valid &&
        a.header?.tile_type === 'mvt' &&
        a.basemap_schema === 'protomaps-basemap' &&
        (a.schema_version ?? '').split('.')[0] === SCHEMA_MAJOR &&
        /^\/tiles\/[A-Za-z0-9][A-Za-z0-9_-]*\.pmtiles$/.test(a.url),
    ) ?? null
  )
}

/** the MapLibre source URL of a same-origin archive path */
export function sourceUrl(path: string, origin: string = window.location.origin): string {
  return `pmtiles://${origin}${path}`
}

function rgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
  const n = parseInt(full.slice(0, 6), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

/** a colour between a (t = 0) and b (t = 1), in sRGB */
export function mix(a: string, b: string, t: number): string {
  const [ar, ag, ab] = rgb(a)
  const [br, bg, bb] = rgb(b)
  const c = (x: number, y: number) => Math.round(x + (y - x) * t).toString(16).padStart(2, '0')
  return `#${c(ar, br)}${c(ag, bg)}${c(ab, bb)}`
}

function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((v) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** every colour of the Protomaps flavour, derived from the theme's tokens (muted: the data stays in front) */
export function basemapFlavor(p: Palette): Flavor {
  const earth = p['map-background']
  const dark = luminance(earth) < 0.2
  const up = dark ? p.ink : '#ffffff' // roads are lighter than the ground in both themes
  const road = mix(earth, up, dark ? 0.07 : 0.55)
  const major = mix(earth, up, dark ? 0.12 : 0.8)
  const casing = mix(earth, dark ? '#000000' : p.ink, dark ? 0.25 : 0.07)
  const water = mix(earth, p.info, dark ? 0.16 : 0.16)
  const green = mix(earth, p.success, dark ? 0.1 : 0.07)
  const zone = mix(earth, p.ink, dark ? 0.02 : 0.025)
  const sand = mix(earth, p.warning, 0.06)
  const line = mix(earth, p['ink-3'], dark ? 0.3 : 0.35)
  const label = p['ink-3']

  const base = namedFlavor('light') // structure only: every colour below is replaced
  const out: Record<string, unknown> = {}
  for (const key of Object.keys(base) as (keyof Flavor)[]) {
    const k = String(key)
    let c: string
    if (k === 'background' || k === 'earth' || k === 'buildings') c = earth
    else if (k.includes('label')) c = label
    else if (k === 'water') c = water
    else if (/park|wood|scrub|zoo/.test(k)) c = green
    else if (k === 'glacier') c = mix(earth, '#ffffff', 0.3)
    else if (k === 'sand' || k === 'beach') c = sand
    else if (k === 'runway') c = mix(earth, p.ink, 0.08)
    else if (k === 'railway' || k === 'boundaries') c = line
    else if (k.includes('casing')) c = casing
    else if (k.startsWith('tunnel_')) c = mix(road, earth, 0.45)
    else if (/highway|major/.test(k)) c = major
    else if (/minor|link|other|pier|service/.test(k)) c = road
    else c = zone // hospital, industrial, school, military, aerodrome, pedestrian
    out[k] = c
  }
  out.landcover = {
    barren: earth,
    farmland: mix(earth, p.success, 0.04),
    forest: green,
    glacier: mix(earth, '#ffffff', 0.3),
    grassland: mix(earth, p.success, 0.05),
    scrub: mix(earth, p.success, 0.05),
    urban_area: earth,
  }
  out.pois = base.pois
  return out as unknown as Flavor
}

/** the basemap's layers for a theme: no symbols, no background (the map has its own), no buildings */
export function basemapLayers(p: Palette): LayerSpecification[] {
  return (layers(BASEMAP_SOURCE, basemapFlavor(p)) as unknown as LayerSpecification[])
    .filter((l) => l.type !== 'symbol' && l.type !== 'background' && l.id !== 'buildings')
    .map((l) => ({ ...l, id: BASEMAP_PREFIX + l.id }) as LayerSpecification)
}

/** attribution texts joined without repeated parts ("a · b" + "b · c" = "a · b · c") */
export function mergeAttribution(...texts: (string | null | undefined)[]): string {
  const parts: string[] = []
  for (const text of texts)
    for (const part of (text ?? '').split(' · ').map((s) => s.trim()))
      if (part && !parts.includes(part)) parts.push(part)
  return parts.join(' · ')
}

/** MapLibre inserts attribution as HTML: plain text is escaped first */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)
}
