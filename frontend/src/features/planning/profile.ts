/**
 * The elevation and line-of-sight profile (bns.geospatial.profile, POST /planning/profile) as chart series: the
 * surface (ground and the buildings crossed, with their current heights), the straight line from the antenna to the
 * point, the first Fresnel zone around it and the 60 % clearance boundary. Geometry only: received power comes from
 * the ray tracer.
 */
import type { LosProfileOut, LosProfileOutObstructionsItem } from '@/api/generated/model'

export interface ProfileSample {
  d: number
  surface: number
  line: number
  fresnel: number
  building: string | null
}

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

export function profileSamples(p: Pick<LosProfileOut, 'samples'>): ProfileSample[] {
  return (p.samples ?? []).flatMap((s) => {
    const r = s as Record<string, unknown>
    const d = num(r.d_m)
    const surface = num(r.surface_m)
    const line = num(r.line_m)
    const fresnel = num(r.fresnel_m)
    if (d === null || surface === null || line === null || fresnel === null) return []
    return [{ d, surface, line, fresnel, building: typeof r.building_id === 'string' ? r.building_id : null }]
  })
}

export interface ProfileSeries {
  surface: [number, number][]
  line: [number, number][]
  upper: [number, number][]
  lower: [number, number][]
  clear60: [number, number][]
}

export function profileSeries(samples: ProfileSample[]): ProfileSeries {
  return {
    surface: samples.map((s) => [s.d, s.surface]),
    line: samples.map((s) => [s.d, s.line]),
    upper: samples.map((s) => [s.d, s.line + s.fresnel]),
    lower: samples.map((s) => [s.d, s.line - s.fresnel]),
    clear60: samples.map((s) => [s.d, s.line - 0.6 * s.fresnel]),
  }
}

/** clear: line of sight and 60 % of the first Fresnel zone free; fresnel: line of sight, zone obstructed; blocked */
export function profileVerdict(p: Pick<LosProfileOut, 'los' | 'fresnel_clear'>): 'clear' | 'fresnel' | 'blocked' {
  return !p.los ? 'blocked' : p.fresnel_clear ? 'clear' : 'fresnel'
}

export function blockers(p: Pick<LosProfileOut, 'obstructions'>): LosProfileOutObstructionsItem[] {
  return (p.obstructions ?? []).filter((o) => (o as Record<string, unknown>).blocks === true)
}
