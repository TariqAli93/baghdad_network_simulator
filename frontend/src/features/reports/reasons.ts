/**
 * Why an export of the Reports screen is unavailable, as the prerequisite the user can act on (shown by
 * ExplainedAction). Each function returns null when the export can be asked for. Pure: tests/unit/reports-reasons.spec.ts.
 */
type T = (key: string, values?: Record<string, unknown>) => string

/** one export is built at a time; the export being built shows its own progress */
export function busyReason(busy: string | null, key: string, t: T): string | null {
  return busy && busy !== key ? t('reports.reasons.busy') : null
}

/** a GeoTIFF needs one of the run's result grids */
export function geotiffReason(busy: string | null, grid: string | null, grids: number, t: T): string | null {
  if (!grids) return t('reports.reasons.noGrid')
  if (!grid) return t('reports.reasons.pickGrid')
  return busyReason(busy, 'geotiff', t)
}

/** a publication figure needs one of the figures the backend can redraw for the run */
export function figureReason(busy: string | null, figure: string | null, figures: number, t: T): string | null {
  if (!figures) return t('reports.reasons.noFigure')
  if (!figure) return t('reports.reasons.pickFigure')
  return busyReason(busy, 'figure', t)
}

/** the resolution applies to PNG only (SVG keeps the figure as vectors and text) */
export function dpiReason(format: 'svg' | 'png', t: T): string | null {
  return format === 'svg' ? t('reports.reasons.svgDpi') : null
}
