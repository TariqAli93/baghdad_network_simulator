/**
 * Keyboard shortcuts (A7). One global listener; screens register their keys while mounted.
 *
 * - Keys never fire while typing (inputs, text areas, selects, contenteditable), except Escape and the
 *   command palette.
 * - Browser keys are left alone: no Ctrl+W/T/N/L/R/Tab, no F-keys, no Ctrl+Shift+I. The studio uses Ctrl+K,
 *   Ctrl+S, Ctrl+Z/Ctrl+Y (also Ctrl+Shift+Z), Ctrl+Enter, Alt+1–7, single letters and digits without modifiers.
 * - Match by `event.key` (layout-aware letters) with `event.code` for digits, so Arabic keyboard layouts work.
 */
import { onShown } from '@/composables/screen'

export interface Shortcut {
  /** e.g. "ctrl+k", "alt+3", "a", "delete", "escape", "ctrl+shift+z", "digit1" */
  keys: string
  run: (e: KeyboardEvent) => void
  /** also fire while a text field has focus */
  inInputs?: boolean
  when?: () => boolean
}

const active: Shortcut[][] = []

function typing(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null
  if (!el) return false
  const tag = el.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable
}

// Arabic (and other) layouts: map the physical key to the Latin letter of a US layout for single-letter keys
function letter(e: KeyboardEvent): string {
  if (/^Key[A-Z]$/.test(e.code)) return e.code.slice(3).toLowerCase()
  if (/^Digit[0-9]$/.test(e.code)) return `digit${e.code.slice(5)}`
  return e.key.toLowerCase()
}

export function signature(e: KeyboardEvent): string {
  const parts: string[] = []
  if (e.ctrlKey || e.metaKey) parts.push('ctrl')
  if (e.altKey) parts.push('alt')
  if (e.shiftKey) parts.push('shift')
  const k = letter(e)
  const named: Record<string, string> = { ' ': 'space', esc: 'escape', del: 'delete' }
  parts.push(named[k] ?? k)
  return parts.join('+')
}

function onKey(e: KeyboardEvent): void {
  if (e.defaultPrevented || e.isComposing) return
  const sig = signature(e)
  const isTyping = typing(e)
  // innermost registration (the screen) first, then the shell
  for (let i = active.length - 1; i >= 0; i--) {
    for (const s of active[i]!) {
      const accepted = s.keys.split(',').map((k) => k.trim())
      if (!accepted.includes(sig)) continue
      if (isTyping && !s.inInputs && sig !== 'escape') continue
      if (s.when && !s.when()) continue
      e.preventDefault()
      s.run(e)
      return
    }
  }
}

let installed = false

/** Register while the component is displayed (a kept-alive screen that is hidden takes no keys). */
export function useShortcuts(shortcuts: Shortcut[]): void {
  onShown(
    () => {
      if (!installed) {
        window.addEventListener('keydown', onKey)
        installed = true
      }
      active.push(shortcuts)
    },
    () => {
      const i = active.indexOf(shortcuts)
      if (i >= 0) active.splice(i, 1)
    },
  )
}
