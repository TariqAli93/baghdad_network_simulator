/**
 * Display helpers of the Study Area statistics (GET /study-areas/{area}/variants/{variant}/statistics): the values
 * come from the core (bns.app.area_statistics, bns.app.configuration, bns.analysis.readiness); nothing is computed
 * here beyond turning recorded values into rows.
 */

export interface ValueRow {
  key: string
  value: string
}

/** an external evaluation's aggregate values as rows (a table of numbers becomes "name value, ...") */
export function evaluationRows(values: Record<string, unknown> | null | undefined): ValueRow[] {
  if (!values) return []
  return Object.entries(values).map(([key, v]) => ({
    key,
    value:
      v != null && typeof v === 'object'
        ? Object.entries(v as Record<string, unknown>)
            .map(([k, n]) => `${k} ${num(n)}`)
            .join(', ')
        : num(v),
  }))
}

function num(v: unknown): string {
  if (typeof v !== 'number') return String(v ?? '—')
  return Number.isInteger(v) ? String(v) : String(Number(v.toFixed(4)))
}

/** observation progress of one priority group, 0..1 (0 when nothing is required) */
export function progress(observed: number, required: number): number {
  return required > 0 ? Math.min(1, observed / required) : 0
}
