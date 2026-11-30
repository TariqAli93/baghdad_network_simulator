/**
 * Display helpers shared by the Projects, Study Area and Network Planning screens. Formatting and grouping of
 * what the backend returned; nothing here computes a scientific quantity.
 */
import type { ExperimentSummary, MigrationListItem, MigrationReport, ProjectSummary, RunListItem, StudyAreaOut } from '@/api/generated/model'
import { ApiError } from '@/api/http'

export type SortDir = 'asc' | 'desc'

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

type T = (key: string) => string
type Te = (key: string) => boolean

/** a recorded height category (observed, estimated, placeholder) in the interface language, else as recorded */
export function categoryLabel(c: string | null | undefined, t: T, te: Te): string {
  return c && te(`studyArea.category.${c}`) ? t(`studyArea.category.${c}`) : (c ?? '—')
}

/** a study area's recorded role ("study district") in the interface language, else as recorded */
export function roleLabel(r: string | null | undefined, t: T, te: Te): string {
  if (!r) return '—'
  const k = `projects.role.${keyOf(r)}`
  return te(k) ? t(k) : r
}

/**
 * One line of the project list, from the studio database (GET /api/v1/projects) or, before any legacy import,
 * from the configured study areas. `key` is the study area name the other screens use (ui.activeProject).
 */
export interface ProjectRow {
  key: string
  name: string
  role: string | null
  approved: boolean | null
  km2: number | null
  experiments: number
  runs: number
  invalidRuns: number
  variants: number | null
  lastActivity: string | null
  projectId: string | null
  /** a configured study area the studio database has no project for (yet) */
  pending?: boolean
  /** the area was created in the studio (its creation record), not configured by hand */
  createdInStudio?: boolean
}

/** database projects as list rows (the project's study area names the row; counts as the database holds them) */
export function rowsFromProjects(projects: readonly ProjectSummary[]): ProjectRow[] {
  return projects.map((p) => {
    const a = p.study_areas[0]
    return {
      key: p.legacy_area ?? a?.name ?? p.id,
      name: p.name,
      role: a?.role ?? null,
      approved: a?.approved ?? null,
      km2: a ? a.area_m2 / 1e6 : null,
      experiments: p.counts.experiments,
      runs: p.counts.runs,
      invalidRuns: p.counts.invalid_runs,
      variants: p.counts.scene_builds,
      lastActivity: p.last_activity,
      projectId: p.id,
    }
  })
}

/** configured study areas as list rows (the fallback while the database holds no project) */
export function rowsFromAreas(areas: readonly StudyAreaOut[], counts: Map<string, AreaCounts>): ProjectRow[] {
  return areas.map((a) => ({
    key: a.name,
    name: a.name,
    role: a.role,
    approved: a.approved,
    km2: receiverKm2(a),
    experiments: counts.get(a.name)?.experiments ?? 0,
    runs: counts.get(a.name)?.runs ?? 0,
    invalidRuns: counts.get(a.name)?.invalidRuns ?? 0,
    variants: a.variants.length,
    lastActivity: null,
    projectId: null,
    createdInStudio: !!a.created_in_studio,
  }))
}

/**
 * The database's projects, followed by the configured study areas it does not hold (the data import adds a study area
 * once it has a scene, an experiment or a run; an area created in the Study Area screen gets there with its first scene
 * build): such a project is listed at once, marked as pending with the reason that fits its origin
 * (pendingNote), with its counts from the experiment and run lists.
 */
export function rowsWithPending(projects: readonly ProjectSummary[], areas: readonly StudyAreaOut[], counts: Map<string, AreaCounts>): ProjectRow[] {
  const rows = rowsFromProjects(projects)
  const known = new Set(rows.map((r) => r.key))
  return [...rows, ...rowsFromAreas(areas.filter((a) => !known.has(a.name)), counts).map((r) => ({ ...r, pending: true }))]
}

/** why a pending row is not a database project yet: created here (its first build adds it), or configured by hand */
export function pendingNote(r: Pick<ProjectRow, 'pending' | 'createdInStudio'>): 'projects.pendingStudio' | 'projects.pendingConfigured' | null {
  if (!r.pending) return null
  return r.createdInStudio ? 'projects.pendingStudio' : 'projects.pendingConfigured'
}

/** the row the screen opens on: the active project, else the study district, else the first */
export function defaultRow(rows: readonly ProjectRow[], active: string | null): ProjectRow | null {
  return rows.find((r) => r.key === active) ?? rows.find((r) => r.role === 'study district') ?? rows[0] ?? null
}

/**
 * What the Projects page shows: the selected project (its experiments and runs), or one of the studio-wide pages its
 * index lists under the register (they are the same for every project). Kept in the address (?view=), so a page can be
 * linked and reloaded.
 */
export const STUDIO_VIEWS = ['processes', 'status', 'import', 'incomplete'] as const
export type StudioView = (typeof STUDIO_VIEWS)[number]
export type ProjectsView = 'project' | StudioView

export function viewOf(query: unknown): ProjectsView {
  const v = Array.isArray(query) ? query[0] : query
  return (STUDIO_VIEWS as readonly unknown[]).includes(v) ? (v as StudioView) : 'project'
}

/** the jobs still to finish (queued, running or cancelling), as the index counts them */
export function activeJobs(jobs: readonly { state: string }[]): number {
  return jobs.filter((j) => j.state === 'queued' || j.state === 'running' || j.state === 'cancelling').length
}

export interface MigrationTotals {
  imported: number
  updated: number
  skipped: number
  conflicts: number
  unsupported: number
  errors: number
  missing: number
  warnings: number
}

function total(counts: Record<string, number> | number): number {
  return typeof counts === 'number' ? counts : Object.values(counts).reduce((s, n) => s + n, 0)
}

/** the outcome counts of a legacy import, from its list item or its full report (entity counts summed) */
export function migrationTotals(r: MigrationListItem | MigrationReport): MigrationTotals {
  const lists = 'missing_artifacts' in r && Array.isArray(r.missing_artifacts)
  const rep = r as MigrationReport
  const item = r as MigrationListItem
  return {
    imported: total(r.imported),
    updated: total(r.updated),
    skipped: total(r.skipped),
    conflicts: lists ? rep.conflicts.length : item.conflicts,
    unsupported: lists ? rep.unsupported.length : item.unsupported,
    errors: lists ? rep.errors.length : item.errors,
    missing: lists ? rep.missing_artifacts.length : item.missing_artifacts,
    warnings: lists ? rep.warnings.length : item.warnings,
  }
}

export interface EntityOutcome {
  entity: string
  imported: number
  updated: number
  skipped: number
}

/** per-entity outcome rows of a report, sorted by entity name (identifiers: never translated) */
export function entityOutcomes(r: Pick<MigrationReport, 'imported' | 'updated' | 'skipped'>): EntityOutcome[] {
  const names = new Set([...Object.keys(r.imported), ...Object.keys(r.updated), ...Object.keys(r.skipped)])
  return [...names].sort().map((entity) => ({
    entity,
    imported: r.imported[entity] ?? 0,
    updated: r.updated[entity] ?? 0,
    skipped: r.skipped[entity] ?? 0,
  }))
}
