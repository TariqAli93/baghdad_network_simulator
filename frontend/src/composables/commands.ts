/**
 * Screen commands for the command palette: a screen registers what it can do (add station, run, switch view)
 * while it is mounted; the palette lists them before the global commands.
 */
import { shallowRef, watchEffect, type Component, type WatchStopHandle } from 'vue'

import { onShown } from '@/composables/screen'

export interface Command {
  id: string
  label: string
  hint?: string
  icon: Component
  run: () => void
}

const list = shallowRef<Command[]>([])
const sources = new Map<symbol, Command[]>()

function refresh(): void {
  list.value = [...sources.values()].flat()
}

export function useCommands(): { list: typeof list } {
  return { list }
}

/** Register a screen's commands while it is displayed; they are recomputed reactively from its state. */
export function provideCommands(commands: () => Command[]): void {
  const key = Symbol('commands')
  let stop: WatchStopHandle | undefined
  onShown(
    () => {
      stop = watchEffect(() => {
        sources.set(key, commands())
        refresh()
      })
    },
    () => {
      stop?.()
      sources.delete(key)
      refresh()
    },
  )
}
