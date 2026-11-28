/**
 * Display geometry on the WGS84 ellipsoid for map overlays (sector wedges, the measure tool). Display only:
 * simulation coordinates are the scene's local metres, converted by the backend (pyproj).
 */
const A = 6378137.0
const E2 = 6.69437999014e-3

/** metres per degree of latitude and of longitude at a latitude (WGS84 radii of curvature) */
export function metresPerDegree(latDeg: number): { lat: number; lon: number } {
  const phi = (latDeg * Math.PI) / 180
  const s = Math.sin(phi)
  const w = Math.sqrt(1 - E2 * s * s)
  const meridional = (A * (1 - E2)) / (w * w * w)
  const normal = A / w
  return { lat: (Math.PI / 180) * meridional, lon: (Math.PI / 180) * normal * Math.cos(phi) }
}

/** offset a point by metres east and north (local tangent plane; exact enough within a few km) */
export function offset(lon: number, lat: number, east: number, north: number): [number, number] {
  const m = metresPerDegree(lat)
  return [lon + east / m.lon, lat + north / m.lat]
}

/** distance in metres between two nearby points (local tangent plane at their mean latitude) */
export function distance(a: [number, number], b: [number, number]): number {
  const m = metresPerDegree((a[1] + b[1]) / 2)
  return Math.hypot((b[0] - a[0]) * m.lon, (b[1] - a[1]) * m.lat)
}

/** a sector wedge: compass bearing (0 = north, clockwise), half-power beamwidth, radius in metres */
export function wedge(lon: number, lat: number, bearingDeg: number, beamwidthDeg: number, radiusM: number): [number, number][] {
  const ring: [number, number][] = [[lon, lat]]
  const steps = 16
  for (let i = 0; i <= steps; i++) {
    const b = ((bearingDeg - beamwidthDeg / 2 + (beamwidthDeg * i) / steps) * Math.PI) / 180
    ring.push(offset(lon, lat, radiusM * Math.sin(b), radiusM * Math.cos(b)))
  }
  ring.push([lon, lat])
  return ring
}
