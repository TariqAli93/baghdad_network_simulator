/**
 * Screens are kept alive between visits (KeepAlive in AppShell), so "mounted" does not mean "shown".
 * useScreenActive is true while the screen is the one displayed; screens render their teleported toolbar and
 * status items only then. onShown runs a callback each time the screen becomes / stops being displayed.
 */
import { onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, type Ref } from 'vue'

export function onShown(show: () => void, hide: () => void): void {
  let shown = false
  const on = () => {
    if (!shown) {
      shown = true
      show()
    }
  }
  const off = () => {
    if (shown) {
      shown = false
      hide()
    }
  }
  onMounted(on) // also inside KeepAlive, onActivated follows on first mount; `shown` keeps it single
  onActivated(on)
  onDeactivated(off)
  onBeforeUnmount(off)
}

export function useScreenActive(): Ref<boolean> {
  const active = ref(false)
  onShown(
    () => (active.value = true),
    () => (active.value = false),
  )
  return active
}
