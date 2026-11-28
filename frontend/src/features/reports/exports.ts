/**
 * Reports & Export helpers (no business logic: every export is built by the backend from the run's records and
 * published as an artifact; these only order, label and download what the API returns).
 */
import type { ArtifactOut, GridRef, ParameterSourceOut } from '@/api/generated/model'

/** a byte count as the file list shows it (binary prefixes, one decimal) */
export function formatBytes(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return '—'
  if (n < 1024) return `${n} B`
  const units = ['KiB', 'MiB', 'GiB']
  let v = n / 1024
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(1)} ${units[i]}`
}

export interface GridChoice {
  value: string
  carrier: string
  layer: string
  generation: boolean
}

/** the run's grids for the GeoTIFF export: carriers in the run's order, generation layers after them */
export function gridChoices(grids: GridRef[] | undefined): GridChoice[] {
  const list = (grids ?? []).map((g) => ({ value: `${g.carrier}/${g.layer}`, carrier: g.carrier, layer: g.layer, generation: g.carrier.startsWith('generation_') }))
  return [...list.filter((g) => !g.generation), ...list.filter((g) => g.generation)]
}

export function splitGrid(value: string): { carrier: string; layer: string } {
  const i = value.indexOf('/')
  return { carrier: value.slice(0, i), layer: value.slice(i + 1) }
}

/** start the browser's download of a published artifact (same origin; the server sends it as an attachment) */
export function downloadArtifact(a: Pick<ArtifactOut, 'url' | 'filename'>, doc: Document = document): void {
  const link = doc.createElement('a')
  link.href = a.url
  link.download = a.filename
  link.rel = 'noopener'
  doc.body.appendChild(link)
  link.click()
  link.remove()
}

export interface SourceGroup {
  entity: ParameterSourceOut['entity']
  rows: ParameterSourceOut[]
}

/** parameter rows grouped by entity, in the order the backend lists them */
export function sourceGroups(rows: ParameterSourceOut[] | undefined): SourceGroup[] {
  const out: SourceGroup[] = []
  for (const r of rows ?? []) {
    const g = out.find((x) => x.entity === r.entity)
    if (g) g.rows.push(r)
    else out.push({ entity: r.entity, rows: [r] })
  }
  return out
}

/** a configured value as text (lists and objects as JSON, numbers as written) */
export function valueText(value: unknown): string {
  if (value == null) return '—'
  if (typeof value === 'number') return String(value)
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}
