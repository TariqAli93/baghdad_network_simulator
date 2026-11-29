/**
 * "Distribute stations" (bns.app.distribution, POST /planning/distribute): the hexagonal grid of the carrier's
 * estimated cell radius snapped to eligible roofs. A suggestion to edit, not an optimised or minimal set; the new
 * stations are added to the design as one edit by the parent.
 */
import type { DistributionOut } from '@/api/generated/model'

/** a point the parent may draw on its map while the suggestion is open */
export interface PreviewPoint {
  lon: number
  lat: number
  kind: 'station' | 'unplaced' | 'candidate'
  id: string | null
}

export interface DistributionSummary {
  added: number
  unplaced: number
  /** lattice points inside the receiver area without a free eligible roof in reach */
  unplacedInside: number
  /** points outside the area (their cells reach into it) without a roof in reach */
  unplacedOutside: number
  radiusM: number
  spacingM: number
  limited: string | null
}

export function distributionSummary(d: Pick<DistributionOut, 'added' | 'unplaced' | 'points' | 'radius_m' | 'spacing_m' | 'radius'>): DistributionSummary {
  const open = (d.points ?? []).filter((p) => (p as Record<string, unknown>).station_id == null)
  const inside = open.filter((p) => (p as Record<string, unknown>).inside_area === true).length
  const limited = (d.radius as Record<string, unknown> | undefined)?.limited
  return {
    added: d.added,
    unplaced: d.unplaced,
    unplacedInside: inside,
    unplacedOutside: open.length - inside,
    radiusM: d.radius_m,
    spacingM: d.spacing_m,
    limited: typeof limited === 'string' ? limited : null,
  }
}

/** the new stations (bns.app.workspace.Station records) as the core placed them, a copy for the parent's edit */
export function stationsToAdd(d: Pick<DistributionOut, 'stations'>): Record<string, unknown>[] {
  return (d.stations ?? []).map((s) => ({ ...(s as Record<string, unknown>) }))
}
