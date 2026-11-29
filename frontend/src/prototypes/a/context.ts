/**
 * Direction A's own interface state, shared by its panes (one instance per prototype page): which carrier the
 * inspector shows, the command palette, the context menu, short messages. Everything scientific stays in the studio's
 * stores and composables (features/studio); this is presentation state only.
 */
import { inject, provide, ref, shallowRef, type InjectionKey } from 'vue'

import { useStudioStore } from '@/features/studio/store'

export interface ContextTarget {
  kind: 'station' | 'map'
  id?: string
  lon?: number
  lat?: number
  x: number
  y: number
}

export type ResultsTab = 'summary' | 'cdf' | 'generations' | 'profile' | 'autoplan' | 'log'

export interface Toast {
  text: string
  error?: boolean
  at: number
}

function createInstrument() {
  const studio = useStudioStore()
  /** the carrier shown in the inspector's carrier sheet (null: the sheet of the selection or the experiment) */
  const inspectCarrier = ref<string | null>(null)
  const paletteOpen = ref(false)
  /** the results bay's tab */
  const resultsTab = ref<ResultsTab>('summary')
  const menu = shallowRef<ContextTarget | null>(null)
  const toast = shallowRef<Toast | null>(null)
  let timer: ReturnType<typeof setTimeout> | null = null

  function say(text: string, error = false): void {
    toast.value = { text, error, at: Date.now() }
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => (toast.value = null), error ? 7000 : 4000)
  }

  /** inspect a carrier: the station selection is cleared, so the sheet shows one object */
  function inspect(carrierId: string | null): void {
    if (carrierId) studio.select(null)
    inspectCarrier.value = carrierId
  }

  return { inspectCarrier, paletteOpen, resultsTab, menu, toast, say, inspect }
}

export type Instrument = ReturnType<typeof createInstrument>
const KEY: InjectionKey<Instrument> = Symbol('proto-a-instrument')

export function provideInstrument(): Instrument {
  const i = createInstrument()
  provide(KEY, i)
  return i
}

export function useInstrument(): Instrument {
  const i = inject(KEY)
  if (!i) throw new Error('useInstrument() outside the Direction A studio')
  return i
}
