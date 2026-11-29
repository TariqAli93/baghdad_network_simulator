/**
 * Station label placement on the map (issue 5): each label goes where it covers neither its own sector wedges, other
 * markers, other labels, nor (as far as possible) other stations' wedges. Candidates are the middles of the angular
 * gaps between the station's sector bearings (largest gap first), then the eight compass points; a label that fits
 * nowhere is hidden (the marker keeps its name as its accessible name and tooltip; a selected station always shows
 * its label). Screen geometry only (pixels, angles clockwise from screen up); nothing scientific.
 */

export interface LabelInput {
  id: string
  /** marker centre on screen */
  x: number
  y: number
  /** label box size */
  w: number
  h: number
  /** sector bearings on screen (compass bearing minus the map bearing), degrees clockwise from up */
  bearings: number[]
  /** wedge radius on screen */
  wedgePx: number
  /** placed first and never hidden */
  pinned: boolean
}

export interface LabelPlacement {
  id: string
  /** label box top-left relative to the marker centre */
  dx: number
  dy: number
  visible: boolean
}

type Box = { x0: number; y0: number; x1: number; y1: number }

const MARK_R = 8 // marker radius incl. halo
const GAP_R = 11 // distance from the centre to the label's anchor
const MARGIN = 2

const norm = (a: number) => ((a % 360) + 360) % 360
const angDiff = (a: number, b: number) => {
  const d = Math.abs(norm(a) - norm(b))
  return d > 180 ? 360 - d : d
}

/** candidate directions for a station: gap middles (largest first, ties towards east), then compass points */
export function directions(bearings: number[]): number[] {
  const compass = [90, 270, 135, 225, 45, 315, 180, 0]
  if (!bearings.length) return compass
  const b = [...new Set(bearings.map(norm))].sort((x, y) => x - y)
  const gaps = b.map((v, i) => {
    const next = i + 1 < b.length ? b[i + 1]! : b[0]! + 360
    return { mid: norm(v + (next - v) / 2), size: next - v }
  })
  gaps.sort((p, q) => q.size - p.size || angDiff(p.mid, 90) - angDiff(q.mid, 90))
  const rest = compass.filter((c) => b.every((x) => angDiff(c, x) > 40)).sort((p, q) => Math.min(...b.map((x) => angDiff(q, x))) - Math.min(...b.map((x) => angDiff(p, x))))
  return [...gaps.map((g) => g.mid), ...rest]
}

/** the label box for a direction (anchored on the side facing the marker) */
export function boxFor(s: Pick<LabelInput, 'x' | 'y' | 'w' | 'h'>, angle: number): Box {
  const rad = (angle * Math.PI) / 180
  const ux = Math.sin(rad)
  const uy = -Math.cos(rad)
  const ax = s.x + GAP_R * ux
  const ay = s.y + GAP_R * uy
  const x0 = ux > 0.38 ? ax : ux < -0.38 ? ax - s.w : ax - s.w / 2
  const y0 = uy < -0.38 ? ay - s.h : uy > 0.38 ? ay : ay - s.h / 2
  return { x0, y0, x1: x0 + s.w, y1: y0 + s.h }
}

function overlaps(a: Box, b: Box): boolean {
  return a.x0 < b.x1 + MARGIN && b.x0 < a.x1 + MARGIN && a.y0 < b.y1 + MARGIN && b.y0 < a.y1 + MARGIN
}

function hitsCircle(b: Box, cx: number, cy: number, r: number): boolean {
  const nx = Math.max(b.x0, Math.min(cx, b.x1))
  const ny = Math.max(b.y0, Math.min(cy, b.y1))
  return (nx - cx) ** 2 + (ny - cy) ** 2 < r * r
}

/** how many of the box's sample points fall in a station's wedges */
function wedgeHits(b: Box, s: LabelInput, halfBeam: number): number {
  if (!s.bearings.length || s.wedgePx <= 0) return 0
  const pts = [
    [b.x0, b.y0],
    [b.x1, b.y0],
    [b.x0, b.y1],
    [b.x1, b.y1],
    [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2],
  ] as const
  let n = 0
  for (const [px, py] of pts) {
    const dx = px - s.x
    const dy = py - s.y
    const dist = Math.hypot(dx, dy)
    if (dist > s.wedgePx) continue
    const ang = norm((Math.atan2(dx, -dy) * 180) / Math.PI)
    if (s.bearings.some((br) => angDiff(ang, br) <= halfBeam)) n++
  }
  return n
}

/**
 * Places every label; `viewport` is the map's size (labels leaving it are penalised), `beamwidthDeg` the wedges'
 * opening (the traced pattern's half-power beamwidth, from the backend).
 */
export function placeLabels(stations: LabelInput[], viewport: { w: number; h: number }, beamwidthDeg: number | null): LabelPlacement[] {
  const half = (beamwidthDeg ?? 65) / 2
  const order = [...stations].sort((a, b) => Number(b.pinned) - Number(a.pinned))
  const placed: Box[] = []
  const out = new Map<string, LabelPlacement>()
  for (const s of order) {
    let best: { box: Box; cost: number } | null = null
    for (const angle of directions(s.bearings)) {
      const box = boxFor(s, angle)
      if (placed.some((p) => overlaps(box, p))) continue
      if (stations.some((o) => o.id !== s.id && hitsCircle(box, o.x, o.y, MARK_R))) continue
      let cost = 0
      for (const o of stations) cost += wedgeHits(box, o, half) * (o.id === s.id ? 4 : 1)
      if (box.x0 < 0 || box.y0 < 0 || box.x1 > viewport.w || box.y1 > viewport.h) cost += 6
      if (!best || cost < best.cost) best = { box, cost }
      if (cost === 0) break
    }
    if (!best && s.pinned) best = { box: boxFor(s, directions(s.bearings)[0]!), cost: 99 }
    if (best) {
      placed.push(best.box)
      out.set(s.id, { id: s.id, dx: best.box.x0 - s.x, dy: best.box.y0 - s.y, visible: true })
    } else out.set(s.id, { id: s.id, dx: 0, dy: 0, visible: false })
  }
  return stations.map((s) => out.get(s.id)!)
}
