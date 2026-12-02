import { describe, expect, it } from 'vitest'
import { areaKey, placeName, WORLD_TILES, worldSource, worldLayers, WORLD_SOURCE } from '@/features/map/places'
import { palettes } from '@/styles/tokens'

describe('study area names', () => {
  it('selects a named place inside the selection only', () => {
    const places = [
      { name: 'الكرادة', point: [44.4, 33.3] as [number, number], kind: 'suburb' },
      { name: 'بغداد', point: [44.5, 33.4] as [number, number], kind: 'city' },
    ]
    expect(placeName(places, [44.39, 33.29, 44.41, 33.31])).toBe('الكرادة')
    expect(placeName(places, [44.1, 33.1, 44.2, 33.2])).toBeNull()
  })
  it('keeps Arabic names separate from immutable path-safe identifiers', () => {
    expect(areaKey('حي الجامعة', '1234abcd')).toBe('area_1234abcd')
    expect(areaKey('Karrada North', '1234abcd')).toBe('karrada_north_1234abcd')
  })
})

describe('world map source', () => {
  it('uses documented alternative paths on the CSP-allowed host with overzoom', () => {
    expect(worldSource(0)).toMatchObject({ type: 'vector', tiles: [WORLD_TILES[0]], minzoom: 0, maxzoom: 14 })
    expect(WORLD_TILES[0]).toContain('/backup_planet/latest/')
    expect(WORLD_TILES[1]).toContain('/planet/latest/')
    expect(worldSource(1).tiles).toEqual([WORLD_TILES[1]])
    for (const url of WORLD_TILES) {
      expect(new URL(url).origin).toBe('https://tiles.openfreemap.org')
      expect(url).toContain('{z}/{x}/{y}.pbf')
    }
  })
  it('renders the online vector source in both themes without remote glyphs or sprites', () => {
    for (const palette of [palettes.light, palettes.dark]) {
      const layers = worldLayers(palette)
      expect(layers.every(l => 'source' in l && l.source === WORLD_SOURCE && l.type !== 'symbol')).toBe(true)
      expect(layers.map(l => l.id)).toContain('world-roads')
      expect(layers.map(l => l.id)).toContain('world-places')
    }
  })
})
