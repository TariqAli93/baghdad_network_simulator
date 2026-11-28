/**
 * Screen commands for the command palette: a screen registers what it can do (add station, run, switch view)
 * while it is mounted; the palette lists them before the global commands.
 */
import { onBeforeUnmount, onMounted, shallowRef, watchEffect, type Component, type WatchStopHandle } from 'vue'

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

/** Register a screen's commands; they are recomputed reactively from the screen's state. */
export function provideCommands(commands: () => Command[]): void {
  const key = Symbol('commands')
  let stop: WatchStopHandle | undefined
  onMounted(() => {
    stop = watchEffect(() => {
      sources.set(key, commands())
      refresh()
    })
  })
  onBeforeUnmount(() => {
    stop?.()
    sources.delete(key)
    refresh()
  })
}
