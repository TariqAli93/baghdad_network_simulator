/**
 * Sheets (components/Sheet.vue): which edge resizes, how a pointer move or a key changes the size in either reading
 * direction (pure, unit-tested), and the sizes and fold states kept in this browser (localStorage, guarded: blocked
 * storage only means the defaults come back for the next visit).
 */
import { reactive, watch } from 'vue'

/** the sheet's edge that carries the resize grip, in logical terms */
export type SheetEdge = 'inline-start' | 'inline-end' | 'block-start' | 'block-end'

/** the size change of a pointer move (dx, dy in screen pixels) for a grip on `edge` */
export function resizeDelta(edge: SheetEdge, rtl: boolean, dx: number, dy: number): number {
  switch (edge) {
    case 'inline-end':
      return rtl ? -dx : dx
    case 'inline-start':
      return rtl ? dx : -dx
    case 'block-start':
      return -dy
    case 'block-end':
      return dy
  }
}

/** the size change of a key on the grip (arrows toward the edge grow, away shrink; Shift: larger steps), else null */
export function keyDelta(edge: SheetEdge, rtl: boolean, key: string, shift: boolean): number | null {
  const step = shift ? 48 : 16
  const towards: Record<SheetEdge, string> = {
    'inline-end': rtl ? 'ArrowLeft' : 'ArrowRight',
    'inline-start': rtl ? 'ArrowRight' : 'ArrowLeft',
    'block-start': 'ArrowUp',
    'block-end': 'ArrowDown',
  }
  const away: Record<string, string> = { ArrowLeft: 'ArrowRight', ArrowRight: 'ArrowLeft', ArrowUp: 'ArrowDown', ArrowDown: 'ArrowUp' }
  if (key === towards[edge]) return step
  if (key === away[towards[edge]]) return -step
  return null
}

export function clampSize(v: number, min: number, max: number): number {
  return Math.round(Math.min(max, Math.max(min, v)))
}

export interface SheetState {
  size: number
  collapsed: boolean
}

const KEY = 'bns-studio.sheets.v1'
let states: Record<string, SheetState> | null = null

function load(): Record<string, SheetState> {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Record<string, Partial<SheetState>>
    const out: Record<string, SheetState> = {}
    for (const [id, s] of Object.entries(raw)) if (typeof s?.size === 'number' && typeof s?.collapsed === 'boolean') out[id] = { size: s.size, collapsed: s.collapsed }
    return out
  } catch {
    return {}
  }
}

/**
 * The kept state of the sheet `id` (shared by every component that asks for the same id), written to this browser
 * while the calling component lives.
 */
export function useSheetState(id: string, initial: SheetState): SheetState {
  states ??= reactive(load())
  states[id] ??= { ...initial }
  const state = states[id]!
  watch(
    () => [state.size, state.collapsed],
    () => {
      try {
        localStorage.setItem(KEY, JSON.stringify(states))
      } catch {
        /* storage blocked: the sheet keeps its state for this visit */
      }
    },
  )
  return state
}
