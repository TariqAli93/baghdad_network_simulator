import { describe, expect, it, vi } from 'vitest'

vi.mock('maplibre-gl', () => ({ addProtocol: vi.fn() }))

import * as maplibregl from 'maplibre-gl'

import type { TileArchive } from '@/api/generated/model'
import {
  BASEMAP_PREFIX,
  BASEMAP_SOURCE,
  basemapFlavor,
  basemapLayers,
  escapeHtml,
  mergeAttribution,
  mix,
  pickBasemap,
  registerPmtiles,
  sourceUrl,
} from '@/features/map/basemap'
import { palettes } from '@/styles/tokens'

const archive = (over: Partial<TileArchive> = {}): TileArchive => ({
  name: 'baghdad',
  url: '/tiles/baghdad.pmtiles',
  bytes: 3_000_000,
  modified: '2026-11-28T00:00:00Z',
  sha256: '0'.repeat(64),
  valid: true,
  header: {
    tile_type: 'mvt',
    tile_compression: 'gzip',
    min_zoom: 0,
    max_zoom: 15,
    bounds: [44.37, 33.3, 44.45, 33.36],
    center: [44.41, 33.33, 14],
    addressed_tiles: 109,
    tile_contents: 109,
    clustered: true,
  },
  basemap_schema: 'protomaps-basemap',
  schema_version: '4.15.2',
  attribution: 'Basemap: Protomaps · © OpenStreetMap contributors (ODbL)',
  ...over,
})

describe('basemap layers', () => {
  for (const theme of ['light', 'dark'] as const) {
    it(`draws no labels, symbols, patterns or buildings (${theme})`, () => {
      const ls = basemapLayers(palettes[theme])
      expect(ls.length).toBeGreaterThan(30)
      for (const l of ls) {
        expect(l.type).not.toBe('symbol')
        expect(l.type).not.toBe('background')
        expect(l.id.startsWith(BASEMAP_PREFIX)).toBe(true)
        expect((l as { source?: string }).source).toBe(BASEMAP_SOURCE)
        const text = JSON.stringify(l)
        expect(text).not.toMatch(/pattern|icon-image|text-field|glyph|sprite/)
      }
      expect(ls.map((l) => l.id)).not.toContain(`${BASEMAP_PREFIX}buildings`)
      expect(ls.map((l) => l.id)).toContain(`${BASEMAP_PREFIX}water`)
    })
  }

  it('takes its ground from the map token and keeps roads and water muted', () => {
    for (const theme of ['light', 'dark'] as const) {
      const p = palettes[theme]
      const f = basemapFlavor(p)
      expect(f.earth).toBe(p['map-background'])
      expect(f.background).toBe(p['map-background'])
      expect(f.major).not.toBe(f.earth)
      expect(f.water).not.toBe(f.earth)
      for (const value of Object.values(f)) if (typeof value === 'string') expect(value).toMatch(/^#[0-9a-f]{6}$/)
    }
    expect(basemapFlavor(palettes.light).major).not.toBe(basemapFlavor(palettes.dark).major)
    expect(mix('#000000', '#ffffff', 0.5)).toBe('#808080')
  })
})

describe('archive choice', () => {
  it('uses a valid Protomaps v4 vector archive of this origin only', () => {
    expect(pickBasemap([archive()])?.name).toBe('baghdad')
    expect(pickBasemap(undefined)).toBeNull()
    expect(pickBasemap([])).toBeNull()
    for (const bad of [
      { valid: false },
      { schema_version: '3.9.0' },
      { basemap_schema: null },
      { header: { ...archive().header!, tile_type: 'png' } },
      { url: 'https://example.com/tiles/baghdad.pmtiles' },
      { url: '//example.com/tiles/baghdad.pmtiles' },
      { url: '/tiles/../api/v1/x.pmtiles' },
    ] as Partial<TileArchive>[]) {
      expect(pickBasemap([archive(bad)])).toBeNull()
    }
    expect(sourceUrl('/tiles/baghdad.pmtiles', 'http://127.0.0.1:8600')).toBe('pmtiles://http://127.0.0.1:8600/tiles/baghdad.pmtiles')
  })

  it('registers the pmtiles protocol once', () => {
    registerPmtiles()
    registerPmtiles()
    expect(vi.mocked(maplibregl.addProtocol)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(maplibregl.addProtocol).mock.calls[0]![0]).toBe('pmtiles')
  })
})

describe('attribution', () => {
  it('joins texts without repeating a part and escapes HTML', () => {
    expect(mergeAttribution('© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0)', archive().attribution)).toBe(
      '© OpenStreetMap contributors (ODbL) · 3D-GloBFP (CC BY 4.0) · Basemap: Protomaps',
    )
    expect(mergeAttribution('© OpenStreetMap contributors (ODbL)', undefined)).toBe('© OpenStreetMap contributors (ODbL)')
    expect(escapeHtml('<img src=x onerror=alert(1)> & "q"')).toBe('&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot;')
  })
})
