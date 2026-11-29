/**
 * How the roadmap's stages read as a document (pure; configs/roadmap.yaml is the source, nothing is reordered or
 * judged here): the count of each kind of item per stage, the stage's items in runs of one kind (each run becomes a
 * section of the page under its kind's heading, every item keeping its recorded index for its translation), and
 * the keyboard of the stage list.
 */
import type { RoadmapItem, RoadmapItemKind } from '@/api/generated/model'

export const KINDS: readonly RoadmapItemKind[] = ['verified', 'result', 'question']

export interface IndexedItem {
  item: RoadmapItem
  /** the item's position in the stage as recorded (its translation key is i<index>) */
  index: number
}

export interface KindGroup {
  kind: RoadmapItemKind
  items: IndexedItem[]
}

/** How many items of a kind a stage holds. */
export function kindCount(items: readonly RoadmapItem[] | undefined, kind: RoadmapItemKind): number {
  return (items ?? []).filter((i) => i.kind === kind).length
}

/** The items in their recorded order, in runs of one kind (an interleaved list gives one group per run, never reordered). */
export function kindGroups(items: readonly RoadmapItem[] | undefined): KindGroup[] {
  const out: KindGroup[] = []
  ;(items ?? []).forEach((item, index) => {
    const last = out[out.length - 1]
    if (last && last.kind === item.kind) last.items.push({ item, index })
    else out.push({ kind: item.kind, items: [{ item, index }] })
  })
  return out
}

/**
 * The stage a key moves to in the vertical stage list (a tablist): Down / Up, and the arrow keys of the reading
 * direction (the next stage lies at the reading end: ArrowLeft in Arabic, ArrowRight in English), Home and End.
 * Null for any other key.
 */
export function stepTarget(key: string, current: number, count: number, rtl: boolean): number | null {
  if (count <= 0) return null
  const forward = rtl ? 'ArrowLeft' : 'ArrowRight'
  const back = rtl ? 'ArrowRight' : 'ArrowLeft'
  if (key === 'ArrowDown' || key === forward) return Math.min(count - 1, current + 1)
  if (key === 'ArrowUp' || key === back) return Math.max(0, current - 1)
  if (key === 'Home') return 0
  if (key === 'End') return count - 1
  return null
}
