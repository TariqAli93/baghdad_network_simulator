import { describe, expect, it } from 'vitest'

import { ApiError } from '@/api/http'
import { db, errorMessage, ghz, mbps, mhz, pct, stamp } from '@/lib/format'

describe('display formatting shared by every screen (formatting only, values as recorded)', () => {
  it('GHz with one decimal for whole 100 MHz steps, two otherwise; MHz likewise', () => {
    expect(ghz(1.8e9)).toBe('1.8')
    expect(ghz(3.55e9)).toBe('3.55')
    expect(ghz(28e9)).toBe('28.0')
    expect(mhz(20e6)).toBe('20')
    expect(mhz(12.5e6)).toBe('12.5')
  })

  it('percent, Mbit/s and dB; missing or non-numeric values are null (shown as a dash by Qty)', () => {
    expect(pct(0.9134)).toBe('91.3')
    expect(pct(0.9134, 2)).toBe('91.34')
    expect(pct(null)).toBeNull()
    expect(pct(undefined)).toBeNull()
    expect(pct('0.5')).toBeNull()
    expect(mbps(12_345_678)).toBe('12.3')
    expect(mbps(123_456_789)).toBe('123')
    expect(mbps(null)).toBeNull()
    expect(db(-3.25)).toBe('-3.3')
    expect(db(7.123, 2)).toBe('7.12')
    expect(db(undefined)).toBeNull()
  })

  it('a recorded UTC timestamp as "YYYY-MM-DD HH:MM" without conversion, a dash when missing', () => {
    expect(stamp('2026-11-27T16:28:16Z')).toBe('2026-11-27 16:28')
    expect(stamp(null)).toBe('—')
    expect(stamp('')).toBe('—')
  })

  it('an error as one line: the server unreachable, the backend message, or the error message without its class', () => {
    expect(errorMessage(new ApiError(0, 'offline', 'x'), 'offline!')).toBe('offline!')
    expect(errorMessage(new ApiError(422, 'invalid', 'Bad value'), 'offline!')).toBe('Bad value')
    expect(errorMessage(new TypeError('grid size 1 ≠ 2'), 'offline!')).toBe('grid size 1 ≠ 2')
    expect(errorMessage('plain', 'offline!')).toBe('plain')
  })
})
