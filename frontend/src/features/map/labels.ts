/**
 * Station labels without collisions (Atlas, issue 5). In priority order (the selection, stations on air, switched-off
 * ones), each label takes the first compass side — east, west, north, south of its dot — whose box overlaps neither a
 * label already placed nor another station's dot; a label that fits nowhere is hidden (the station keeps its
 * accessible name and tooltip), except one marked `always` (the selection), which takes the east side anyway.
 *
 * Pure and screen-space only (pixels from map.project); compass sides, never the reading direction. O(n²) per call:
 * fine for tens of stations; hundreds would need a grid index (docs/web-studio/phase7-direction-b.md §7).
 */
export type LabelSide = 'e' | 'w' | 'n' | 's'

export interface LabelItem {
  id: string
  /** the dot's centre in screen pixels */
  x: number
  y: number
  /** the label's width in pixels */
  width: number
  /** higher first */
  priority: number
  /** labelled even where it collides (the selection) */
  always?: boolean
}

interface Box {
  x0: number
  y0: number
  x1: number
  y1: number
}

export const LABEL_GEOMETRY = { dot: 9, gap: 6, height: 22 } as const

const SIDES: LabelSide[] = ['e', 'w', 'n', 's']

function hit(a: Box, b: Box): boolean {
  return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1
}

/** the box a label of `width` takes on each side of a dot at (x, y) */
export function labelBoxes(x: number, y: number, width: number): Record<LabelSide, Box> {
  const { dot, gap, height: h } = LABEL_GEOMETRY
  return {
    e: { x0: x + dot + gap, y0: y - h / 2, x1: x + dot + gap + width, y1: y + h / 2 },
    w: { x0: x - dot - gap - width, y0: y - h / 2, x1: x - dot - gap, y1: y + h / 2 },
    n: { x0: x - width / 2, y0: y - dot - gap - h, x1: x + width / 2, y1: y - dot - gap },
    s: { x0: x - width / 2, y0: y + dot + gap, x1: x + width / 2, y1: y + dot + gap + h },
  }
}

/** the side each label takes (null: hidden), keyed by item id */
export function placeLabels(items: readonly LabelItem[]): Map<string, LabelSide | null> {
  const { dot } = LABEL_GEOMETRY
  const order = [...items].sort((a, b) => b.priority - a.priority)
  const dots = items.map((i) => ({ id: i.id, box: { x0: i.x - dot, y0: i.y - dot, x1: i.x + dot, y1: i.y + dot } }))
  const placed: Box[] = []
  const out = new Map<string, LabelSide | null>()
  for (const it of order) {
    const boxes = labelBoxes(it.x, it.y, it.width)
    let side: LabelSide | null = null
    for (const sd of SIDES) {
      const b = boxes[sd]
      if (placed.some((p) => hit(p, b))) continue
      if (dots.some((d) => d.id !== it.id && hit(d.box, b))) continue
      side = sd
      break
    }
    if (!side && it.always) side = 'e'
    if (side) placed.push(boxes[side])
    out.set(it.id, side)
  }
  return out
}
