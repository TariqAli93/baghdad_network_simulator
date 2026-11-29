/**
 * Display formatting shared by every screen (Phase 6: one definition instead of a copy per component). Formatting of
 * recorded or backend-computed values only; nothing here computes a scientific quantity.
 */
import { ApiError } from '@/api/http'

/** carrier frequency in GHz: one decimal for whole 100 MHz steps (3.5), two otherwise (3.55) */
export const ghz = (hz: number): string => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)

/** bandwidth in MHz: whole numbers for whole MHz, one decimal otherwise */
export const mhz = (hz: number): string => (hz / 1e6).toFixed(hz % 1e6 === 0 ? 0 : 1)

const num = (v: unknown): v is number => typeof v === 'number'

/** a fraction as percent; null (Qty shows a dash) when there is no number */
export const pct = (v: unknown, digits = 1): string | null => (num(v) ? (v * 100).toFixed(digits) : null)

/** bit/s as Mbit/s: whole numbers from 100 Mbit/s, one decimal below */
export const mbps = (v: unknown): string | null => (num(v) ? (v / 1e6).toFixed(Math.abs(v) >= 1e8 ? 0 : 1) : null)

/** a value already in dB (or dBm) */
export const db = (v: unknown, digits = 1): string | null => (num(v) ? v.toFixed(digits) : null)

/** a recorded UTC timestamp as "YYYY-MM-DD HH:MM" (the record's own clock; no conversion) */
export function stamp(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16).replace('T', ' ') : '—'
}

/** an error as one line: `offline` when the local server does not answer, else the backend's or the error's message */
export function errorMessage(e: unknown, offline: string): string {
  if (e instanceof ApiError) return e.offline ? offline : e.message
  return String((e as { message?: unknown } | null)?.message ?? e)
}
