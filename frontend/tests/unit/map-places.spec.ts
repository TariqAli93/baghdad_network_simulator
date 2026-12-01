import { describe, expect, it } from 'vitest'
import { areaKey, placeName } from '@/features/map/places'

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
