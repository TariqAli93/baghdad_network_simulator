/**
 * Task 01 (empty workspace): an area's default dataset counts only once its scene is built, so a missing scene shows
 * the empty state instead of a 404 from the buildings request, an endless "loading" or a blank map.
 */
import { describe, expect, it } from 'vitest'

import { builtPrimary, hasScene } from '@/features/study-area/variants'

describe('built scene of an area', () => {
  it('uses the primary variant once its scene is built', () => {
    expect(builtPrimary({ primary_variant: 'osm', variants: ['osm', 'other'] })).toBe('osm')
  })

  it('offers nothing while the primary variant is not built', () => {
    expect(builtPrimary({ primary_variant: 'osm', variants: [] })).toBe('')
    expect(builtPrimary({ primary_variant: 'osm', variants: ['other'] })).toBe('')
  })

  it('offers nothing for an area without a primary variant or without an area', () => {
    expect(builtPrimary({ primary_variant: null, variants: ['osm'] })).toBe('')
    expect(builtPrimary(null)).toBe('')
  })

  it('knows whether a dataset can be drawn', () => {
    expect(hasScene({ variants: ['osm'] }, 'osm')).toBe(true)
    expect(hasScene({ variants: ['osm'] }, 'synthetic')).toBe(false)
    expect(hasScene({ variants: [] }, '')).toBe(false)
    expect(hasScene(null, 'osm')).toBe(false)
  })
})
