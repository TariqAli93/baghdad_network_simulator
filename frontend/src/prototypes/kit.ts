/**
 * Phase 7, visual approval gate A: what the two Simulation Studio prototypes share (docs/web-studio/phase7-prototypes.md).
 *
 * Each direction lives in its own folder (src/prototypes/a, src/prototypes/b) and is opened at /prototype/<a|b>
 * (/prototype/<a|b>/system: its design-system overview), outside the production shell. It reuses the studio's data
 * and logic (stores, composables, the API client) and brings its own presentation: tokens with the production
 * token names (src/styles/tokens.ts), a Vuetify theme pair registered at run time, and its own texts merged into
 * vue-i18n when it opens (never eagerly, so the production start-up payload does not grow).
 */
import { onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useTheme } from 'vuetify'

import type { Palette, ThemeName } from '@/styles/tokens'
import { useUiStore } from '@/stores/ui'

export type Direction = 'a' | 'b'
export type Messages = Record<string, unknown>

/** The Vuetify theme name of a direction in one of the two themes. */
export function themeName(direction: Direction, theme: ThemeName): string {
  return `proto-${direction}-${theme}`
}

/**
 * Register the direction's two palettes as Vuetify themes and follow the studio's light/dark choice with them; the
 * production theme comes back when the prototype closes. Every production colour name must be given (a direction is
 * a complete alternative, and the Tailwind colours read the same --v-theme-* variables).
 */
export function useDirectionTheme(direction: Direction, palettes: Record<ThemeName, Palette>): void {
  const theme = useTheme()
  const ui = useUiStore()
  type Definition = (typeof theme.themes.value)[string]
  for (const t of ['light', 'dark'] as const) {
    // Vuetify merges an added theme into its base light or dark theme (computedThemes), which supplies the on-*
    // colours the type requires; the palette gives every studio colour
    theme.themes.value[themeName(direction, t)] = { dark: t === 'dark', colors: { ...palettes[t] } } as unknown as Definition
  }
  watch(() => ui.theme, (t) => void theme.change(themeName(direction, t)), { immediate: true })
  onBeforeUnmount(() => void theme.change(ui.theme))
}

/** Merge the direction's texts under its namespace (`protoA.*`, `protoB.*`) when it opens. */
export function useDirectionMessages(namespace: string, messages: { ar: Messages; en: Messages }): void {
  const i18n = useI18n({ useScope: 'global' })
  i18n.mergeLocaleMessage('ar', { [namespace]: messages.ar })
  i18n.mergeLocaleMessage('en', { [namespace]: messages.en })
}

/** Every key path of a message tree (the locale parity test). */
export function keyPaths(tree: Messages, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([k, v]) =>
    v !== null && typeof v === 'object' && !Array.isArray(v) ? keyPaths(v as Messages, `${prefix}${k}.`) : [`${prefix}${k}`],
  )
}
