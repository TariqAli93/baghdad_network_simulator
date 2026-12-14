/**
 * Run helpers shared by Analysis, Roadmap and Reports: the run lists the pickers offer and the configuration fields
 * of two runs side by side (the formatting of recorded values is src/lib/format.ts).
 */
import type { NetworkSummary, RunDetail, RunListItem } from '@/api/generated/model'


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

/**
 * The coverage fields a network summary may carry beyond the generated type (newer runs): the coverage share under
 * each criterion (null = that threshold was not set, absent = not recorded by an older run), the thresholds, the
 * network's SINR interference floor and whether the SINR threshold lies below it, and the strongest received power.
 */
export interface CoverageFields {
  coverage_definition?: string | null
  coverage_threshold?: number | null
  coverage_sinr_fraction?: number | null
  coverage_rx_power_fraction?: number | null
  coverage_combined_fraction?: number | null
  sinr_threshold_db?: number | null
  rx_power_threshold_dbm?: number | null
  sinr_interference_floor_db?: number | null
  sinr_threshold_below_interference_floor?: boolean | null
  rx_power_dbm_max?: number | null
}

const signed = (v: number) => String(v).replace('-', '−')
const isSinr = (d: string) => d === 'snr_db' || d === 'sinr_db'

/**
 * The coverage criterion a run recorded (manifests call the SINR criterion "snr_db"): "SINR ≥ X dB", "Rx ≥ X dBm"
 * (rx_power_dbm) or both (combined). The thresholds come from the summary's own fields, else from coverage_threshold.
 */
export function criterion(net: (NetworkSummary & CoverageFields) | CoverageFields | null | undefined): string | null {
  const def = net?.coverage_definition
  if (!net || !def) return null
  const sinr = net.sinr_threshold_db ?? (isSinr(def) || def === 'combined' ? net.coverage_threshold : null) ?? null
  const rx = net.rx_power_threshold_dbm ?? (def === 'rx_power_dbm' ? net.coverage_threshold : null) ?? null
  if (def === 'combined') return sinr != null && rx != null ? `SINR ≥ ${signed(sinr)} dB & Rx ≥ ${signed(rx)} dBm` : null
  if (def === 'rx_power_dbm') return rx != null ? `Rx ≥ ${signed(rx)} dBm` : null
  if (net.coverage_threshold == null) return null
  const what = isSinr(def) ? 'SINR' : def
  const unit = def.endsWith('dbm') ? 'dBm' : 'dB'
  return `${what} ≥ ${signed(net.coverage_threshold)} ${unit}`
}

/** a coverage share as recorded: a fraction, "not set" (null: no threshold) or "not recorded" (absent: older run) */
export type ShareState = { kind: 'value'; value: number } | { kind: 'notSet' } | { kind: 'notRecorded' }
export function coverageShare(net: CoverageFields | null | undefined, key: 'coverage_sinr_fraction' | 'coverage_rx_power_fraction' | 'coverage_combined_fraction'): ShareState {
  if (!net || !(key in net) || net[key] === undefined) return { kind: 'notRecorded' }
  const v = net[key]
  return v === null ? { kind: 'notSet' } : { kind: 'value', value: v }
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
