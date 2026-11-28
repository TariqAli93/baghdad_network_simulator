/**
 * Undo and redo for the Study Area screen (A1): drawn outlines and building observations.
 *
 * An operation knows how to undo and redo itself (restoring a snapshot of the drawn outlines, or calling the
 * server for an observation). The stack runs one operation at a time; an operation that fails stays where it was
 * (the error is reported and nothing moves), so the stack never claims a state the server does not have.
 */
import { computed, ref, shallowRef } from 'vue'

export interface UndoOp {
  /** what the operation did, for the button's title */
  label: string
  undo: () => Promise<void> | void
  redo: () => Promise<void> | void
}

export function createUndoStack(limit = 100) {
  const past = shallowRef<UndoOp[]>([])
  const future = shallowRef<UndoOp[]>([])
  const busy = ref(false)
  const error = shallowRef<unknown>(null)

  function push(op: UndoOp): void {
    past.value = [...past.value.slice(-limit + 1), op]
    future.value = []
  }

  async function step(from: typeof past, to: typeof past, run: (op: UndoOp) => Promise<void> | void, atEnd: boolean): Promise<boolean> {
    if (busy.value) return false
    const op = atEnd ? from.value.at(-1) : from.value[0]
    if (!op) return false
    busy.value = true
    error.value = null
    try {
      await run(op)
      from.value = atEnd ? from.value.slice(0, -1) : from.value.slice(1)
      to.value = atEnd ? [op, ...to.value] : [...to.value, op]
      return true
    } catch (e) {
      error.value = e
      return false
    } finally {
      busy.value = false
    }
  }

  return {
    past,
    future,
    busy,
    error,
    canUndo: computed(() => past.value.length > 0 && !busy.value),
    canRedo: computed(() => future.value.length > 0 && !busy.value),
    push,
    undo: () => step(past, future, (op) => op.undo(), true),
    redo: () => step(future, past, (op) => op.redo(), false),
    clear(): void {
      past.value = []
      future.value = []
      error.value = null
    },
  }
}

export type UndoStack = ReturnType<typeof createUndoStack>
