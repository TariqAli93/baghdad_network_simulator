/**
 * Run helpers shared by Analysis, Roadmap and Reports: formatting of recorded values (never recomputed), the
 * run lists the pickers offer, and the configuration fields of two runs side by side.
 */
import type { NetworkSummary, RunDetail, RunListItem } from '@/api/generated/model'

/** GHz with one decimal for round carriers (3.5), two otherwise (3.55) */
export const ghz = (hz: number): string => (hz / 1e9).toFixed(hz % 1e8 === 0 ? 1 : 2)
export const mhz = (hz: number): string => (hz / 1e6).toFixed(hz % 1e6 === 0 ? 0 : 1)
export const pct = (v: number | null | undefined, digits = 1): string | null => (v == null ? null : (v * 100).toFixed(digits))
export const mbps = (v: number | null | undefined): string | null => (v == null ? null : (v / 1e6).toFixed(Math.abs(v) >= 1e8 ? 0 : 1))
export const db = (v: number | null | undefined, digits = 1): string | null => (v == null ? null : v.toFixed(digits))

export type ClassKind = 'preliminary' | 'custom' | 'sensitivity' | 'baseline' | 'validated' | 'notRecorded'

/** Same mapping as ClassificationBadge (the recorded result decides; nothing is judged here). */
export function classKind(result: string | null | undefined): ClassKind {
  const r = (result ?? '').toLowerCase()
  if (r.includes('validated')) return 'validated'
  if (r.includes('baseline')) return 'baseline'
  if (r.includes('sensitivity')) return 'sensitivity'
  if (r.includes('custom')) return 'custom'
  if (r.includes('not recorded')) return 'notRecorded'
  return 'preliminary'
}

/** "2026-11-27 16:28" (UTC, as recorded) */
export function stamp(created: string | null | undefined): string {
  return created ? created.slice(0, 16).replace('T', ' ') : '—'
}

function newestFirst<T extends { created_utc: string | null }>(list: T[]): T[] {
  return [...list].sort((x, y) => (y.created_utc ?? '').localeCompare(x.created_utc ?? ''))
}

/** Network runs that can be compared: multi-site, not invalidated, newest first. */
export function networkRuns(list: RunListItem[] | undefined): RunListItem[] {
  return newestFirst((list ?? []).filter((r) => r.kind === 'multi_site' && !r.invalid))
}

/** Runs the backend report builder renders (bns.reporting.report), newest first; invalidated runs last. */
export function reportableRuns(list: RunListItem[] | undefined): RunListItem[] {
  const ok = (list ?? []).filter((r) => ['single_site', 'multi_site', 'site_plan'].includes(r.kind))
  return [...newestFirst(ok.filter((r) => !r.invalid)), ...newestFirst(ok.filter((r) => r.invalid))]
}

/** The newest run with more than one carrier, else the newest: the default of a band comparison. */
export function defaultBandRun(list: RunListItem[]): RunListItem | undefined {
  return list.find((r) => r.carriers.length > 1) ?? list[0]
}

/** The coverage criterion a run recorded (manifests call the SINR criterion "snr_db"). */
export function criterion(net: NetworkSummary | null | undefined): string | null {
  if (!net?.coverage_definition || net.coverage_threshold == null) return null
  const what = net.coverage_definition === 'snr_db' || net.coverage_definition === 'sinr_db' ? 'SINR' : net.coverage_definition
  const unit = net.coverage_definition.endsWith('dbm') ? 'dBm' : 'dB'
  return `${what} ≥ ${String(net.coverage_threshold).replace('-', '−')} ${unit}`
}

function text(v: unknown): string {
  return v === null || v === undefined || v === '' ? '—' : String(v)
}

function profileText(p: Record<string, unknown>): string {
  const rays = typeof p.rays_per_site === 'number' ? p.rays_per_site.toExponential(0).replace('+', '') : '—'
  return `${text(p.name)} · ${text(p.cell_size_m)} m · ${rays}`
}

function gridText(r: RunDetail): string {
  const g = r.grid
  return `${g.size_xy.join(' × ')} m · ${g.cell_size_m} m · ${g.shape.join(' × ')} · Rx ${g.height_m} m`
}

export type ConfigKey = 'area' | 'variant' | 'scene' | 'grid' | 'profile' | 'backend' | 'stations' | 'mode'

export interface ConfigRow {
  key: ConfigKey
  a: string
  b: string
  same: boolean
}

/**
 * The recorded configuration of two runs, field by field, as the API exposes it (bns.app.results.COMPARABLE also
 * compares propagation mechanisms, antennas and radio parameters, which the run detail does not carry).
 */
export function configRows(a: RunDetail, b: RunDetail): ConfigRow[] {
  const backend = (r: RunDetail) => {
    const be = (r.backend ?? {}) as Record<string, unknown>
    return `${text(be.name)}${be.variant ? ` · ${String(be.variant)}` : ''}`
  }
  const stations = (r: RunDetail) => String(r.stations.filter((s) => s.in_run).length)
  const fields: [ConfigKey, (r: RunDetail) => string][] = [
    ['area', (r) => r.area.name],
    ['variant', (r) => text(r.area.variant)],
    ['scene', (r) => (r.area.scene_fingerprint ? r.area.scene_fingerprint.slice(0, 12) : '—')],
    ['grid', gridText],
    ['profile', (r) => profileText(r.profile as Record<string, unknown>)],
    ['backend', backend],
    ['mode', (r) => text(r.mode)],
    ['stations', stations],
  ]
  return fields.map(([key, f]) => {
    const va = f(a)
    const vb = f(b)
    return { key, a: va, b: vb, same: va === vb }
  })
}
