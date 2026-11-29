/**
 * Chart helpers shared by Analysis and Network Planning (presentation only).
 *
 * `Chart` merges a caller's `tooltip` over the theme's as a whole (lib/chartTheme.ts, `themedOption`), so a caller that
 * needs a trigger or a value formatter restates Atlas's tooltip look through `tooltip()` instead of losing it.
 * `seriesColor` gives a series that is not a scenario (a run, a plan) the backend's categorical palette
 * (`/presentation` site_colors) in a fixed order, never a status colour.
 */
import { baseOption } from '@/lib/chartTheme'

type Colors = Record<string, string>

export function tooltip(c: Colors, extra: Record<string, unknown>): Record<string, unknown> {
  return { ...(baseOption(c).tooltip as Record<string, unknown>), ...extra }
}

/** the i-th colour of the backend's categorical palette (fixed order; the 9th series repeats the 1st with a dash) */
export function seriesColor(palette: readonly string[] | undefined, i: number, fallback: string): string {
  return palette?.length ? palette[i % palette.length]! : fallback
}
