/**
 * Phase 7 prototypes: each direction's texts exist in both languages with the same keys (as the features' texts do,
 * tests/unit/i18n*.spec.ts), and the theme names of the two directions never collide with the production themes.
 */
import { describe, expect, it } from 'vitest'

import { keyPaths, themeName, type Messages } from '@/prototypes/kit'

const files = import.meta.glob<{ default: Messages }>('../../src/prototypes/*/locales/*.json', { eager: true })

function catalogue(direction: string, lang: 'ar' | 'en'): Messages {
  const hit = Object.entries(files).find(([p]) => p.endsWith(`/prototypes/${direction}/locales/${lang}.json`))
  if (!hit) throw new Error(`missing ${direction}/${lang}.json`)
  return hit[1].default
}

describe('Phase 7 prototype kit', () => {
  it.each(['a', 'b'])('direction %s has every text in Arabic and English', (d) => {
    const ar = keyPaths(catalogue(d, 'ar')).sort()
    const en = keyPaths(catalogue(d, 'en')).sort()
    expect(ar).toEqual(en)
    expect(ar.length).toBeGreaterThan(0)
  })

  it('names a theme per direction and light/dark, apart from the production themes', () => {
    const names = (['a', 'b'] as const).flatMap((d) => (['light', 'dark'] as const).map((t) => themeName(d, t)))
    expect(new Set(names).size).toBe(4)
    expect(names).not.toContain('light')
    expect(names).not.toContain('dark')
  })

  it('lists nested key paths', () => {
    expect(keyPaths({ a: { b: 'x', c: { d: 'y' } }, e: 'z' }).sort()).toEqual(['a.b', 'a.c.d', 'e'])
  })
})
