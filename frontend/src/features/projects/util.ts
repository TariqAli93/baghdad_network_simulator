/**
 * Display helpers shared by the Projects, Study Area and Network Planning screens. Formatting and grouping of
 * what the backend returned; nothing here computes a scientific quantity.
 */
import type { ExperimentSummary, RunListItem, StudyAreaOut } from '@/api/generated/model'
import { ApiError } from '@/api/http'

export type SortDir = 'asc' | 'desc'

/** a recorded UTC timestamp as "YYYY-MM-DD HH:MM" (the record's own clock; no conversion) */
export function stamp(iso: string | null | undefined): string {
  if (!iso) return '—'
  return iso.slice(0, 16).replace('T', ' ')
}

/** carrier frequency in GHz as the studio shows it (one decimal for whole 100 MHz steps) */
export function ghz(hz: number): string {
  return (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
}

/** a stable sort that keeps rows without a key last, whatever the direction */
export function sortRows<T>(rows: readonly T[], key: (row: T) => string | number | null | undefined, dir: SortDir): T[] {
  const sign = dir === 'asc' ? 1 : -1
  return rows
    .map((row, i) => ({ row, i, k: key(row) }))
    .sort((a, b) => {
      const ka = a.k
      const kb = b.k
      if (ka == null || ka === '') return kb == null || kb === '' ? a.i - b.i : 1
      if (kb == null || kb === '') return -1
      if (ka < kb) return -sign
      if (ka > kb) return sign
      return a.i - b.i
    })
    .map((x) => x.row)
}

export interface AreaCounts {
  experiments: number
  runs: number
  invalidRuns: number
}

/** experiments and runs per study area (a project is a study area in the prototype) */
export function countsByArea(areas: readonly StudyAreaOut[], experiments: readonly ExperimentSummary[], runs: readonly RunListItem[]): Map<string, AreaCounts> {
  const out = new Map<string, AreaCounts>(areas.map((a) => [a.name, { experiments: 0, runs: 0, invalidRuns: 0 }]))
  for (const e of experiments) {
    const c = out.get(e.area)
    if (c) c.experiments++
  }
  for (const r of runs) {
    const c = r.area ? out.get(r.area) : undefined
    if (!c) continue
    c.runs++
    if (r.invalid) c.invalidRuns++
  }
  return out
}

/** the project the screens open on: the active one, else the study district, else the first */
export function defaultArea(areas: readonly StudyAreaOut[], active: string | null): StudyAreaOut | null {
  return areas.find((a) => a.name === active) ?? areas.find((a) => a.role === 'study district') ?? areas[0] ?? null
}

/** receiver area in km² from the recorded rectangle (metres) */
export function receiverKm2(area: Pick<StudyAreaOut, 'receiver_area_m'>): number | null {
  const [w, h] = area.receiver_area_m
  return w != null && h != null ? (w * h) / 1e6 : null
}

/** the scenario colour of a carrier: its preset's colour (custom carriers keep their preset's colour) */
export function carrierColor(colors: Record<string, string> | undefined, id: string, preset?: string | null): string | null {
  if (!colors) return null
  return colors[preset ?? id] ?? colors[id] ?? null
}

export interface ErrorInfo {
  offline: boolean
  code: string | null
  message: string
}

export function errorInfo(e: unknown): ErrorInfo {
  if (e instanceof ApiError) return { offline: e.offline, code: e.code, message: e.message }
  if (e instanceof Error) return { offline: false, code: null, message: e.message }
  return { offline: false, code: null, message: String(e) }
}

/** a known value as an i18n key segment ("study district" → "study_district") */
export function keyOf(value: string): string {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_')
}
