import { describe, expect, it } from 'vitest'

import { catalogue } from '@/i18n'

function keys(obj: unknown, prefix = ''): string[] {
  if (obj === null || typeof obj !== 'object') return [prefix]
  return Object.entries(obj as Record<string, unknown>).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k))
}

function value(obj: unknown, path: string): unknown {
  return path.split('.').reduce<unknown>((o, k) => (o as Record<string, unknown> | undefined)?.[k], obj)
}

describe('interface texts', () => {
  const ar = catalogue('ar')
  const en = catalogue('en')

  it('have the same keys in Arabic and English', () => {
    expect(keys(ar).sort()).toEqual(keys(en).sort())
  })

  it('have no empty Arabic texts', () => {
    const empty = keys(ar).filter((k) => typeof value(ar, k) === 'string' && !(value(ar, k) as string).trim())
    expect(empty).toEqual([])
  })

  it('keep the same placeholders in both languages', () => {
    const placeholders = (s: unknown) => (typeof s === 'string' ? (s.match(/\{\w+\}/g) ?? []).sort() : [])
    const differ = keys(en).filter((k) => JSON.stringify(placeholders(value(ar, k))) !== JSON.stringify(placeholders(value(en, k))))
    expect(differ).toEqual([])
  })
})
