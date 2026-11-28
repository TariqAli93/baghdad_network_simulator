/**
 * Which rows of the 5G-site-reuse indicator the roadmap shows (bns.app.evidence.site_reuse computes every row from
 * recorded runs; nothing is computed here): the rows of the chosen evidence run when it qualifies, otherwise the
 * rows of the best-classified, newest qualifying run (the backend's first row).
 */
import type { SiteReuseRow } from '@/api/generated/model'

export interface ReuseView {
  rows: SiteReuseRow[]
  /** the rows belong to the chosen evidence run */
  fromEvidenceRun: boolean
  /** other qualifying runs not shown */
  otherRuns: number
}

export function reuseView(all: SiteReuseRow[] | undefined, evidenceRun: string | null): ReuseView {
  const list = all ?? []
  if (!list.length) return { rows: [], fromEvidenceRun: false, otherRuns: 0 }
  const runs = [...new Set(list.map((r) => r.run))]
  const chosen = evidenceRun && runs.includes(evidenceRun) ? evidenceRun : list[0]!.run
  return { rows: list.filter((r) => r.run === chosen), fromEvidenceRun: chosen === evidenceRun, otherRuns: runs.length - 1 }
}

/** coverage change in percentage points, signed ("+0.5", "−1.1"), or null when either value was not recorded */
export function pointsText(change: number | null | undefined): string | null {
  if (change == null || !Number.isFinite(change)) return null
  const v = change * 100
  const s = Math.abs(v).toFixed(1)
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s
}
