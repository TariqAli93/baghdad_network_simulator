/**
 * Texts of the backend's validation issues: worded from the issue's code and values in the interface language
 * (the English diagnostic of the core when a code has no text). Formatting only.
 */
import type { IssueOut } from '@/api/generated/model'

type T = (key: string, values?: Record<string, unknown>) => string
type Te = (key: string) => boolean

/** a recorded number for a sentence: whole metres above 100, one decimal above 1, three significant digits below */
export function short(v: unknown): unknown {
  if (typeof v !== 'number' || !Number.isFinite(v)) return v
  const a = Math.abs(v)
  if (a >= 100) return v.toFixed(0)
  if (a >= 1) return String(Number(v.toFixed(1)))
  return a === 0 ? '0' : String(Number(v.toPrecision(3)))
}

export function issueText(t: T, te: Te, issue: Pick<IssueOut, 'code' | 'message' | 'station' | 'carrier' | 'values'>): string {
  const key = `studio.issues.${issue.code}`
  if (!te(key)) return issue.message
  const values: Record<string, unknown> = { station: issue.station ?? '', carrier: issue.carrier ?? '' }
  for (const [k, v] of Object.entries(issue.values ?? {})) values[k] = Array.isArray(v) ? v.join(', ') : short(v)
  return t(key, values)
}
