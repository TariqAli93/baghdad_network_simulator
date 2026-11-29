import 'vuetify/styles'

import { createVuetify, type ThemeDefinition } from 'vuetify'
import { ar, en } from 'vuetify/locale'

import { palettes, vuetifyVariables, type ThemeName } from '@/styles/tokens'

import { aliases, lucide } from './icons'

/**
 * The Atlas palettes as Vuetify's two themes (tokens.ts). Text on the sunken, bright and selected surfaces is the ink
 * (Vuetify would otherwise derive black or white for a background colour it has no on- colour for).
 */
function theme(name: ThemeName): ThemeDefinition {
  const p = palettes[name]
  return {
    dark: name === 'dark',
    colors: { ...p, 'surface-light': p['surface-variant'], 'on-surface-sunken': p.ink, 'on-surface-bright': p.ink, 'on-selected-bg': p.ink },
    variables: { ...vuetifyVariables[name] },
  }
}

/**
 * Atlas's component defaults (gate A's prototype root, now global; docs/web-studio/design-system.md §4). Templates do
 * not restyle Vuetify internals: shape and density come from here and from styles/vuetify-settings.scss.
 *
 * - Buttons flat, no ripple, natural case; the named sizes in the Sass settings give 24 / 28 / 34 / 40 px at this
 *   density. Primary actions pass color="primary" (the ink).
 * - Fields outlined on the sunken fill, 34 px, details only when there is something to say.
 * - Windows-like inset switches, a thin slider, quiet lists with rounded rows, menus 6 px off their trigger, tooltips
 *   above their target after 300 ms, a light scrim behind dialogs.
 */
export const vuetify = createVuetify({
  theme: { defaultTheme: 'light', themes: { light: theme('light'), dark: theme('dark') } },
  locale: { locale: 'ar', fallback: 'en', messages: { ar, en }, rtl: { ar: true, en: false } },
  icons: { defaultSet: 'lucide', aliases, sets: { lucide } },
  defaults: {
    global: { ripple: false },
    VBtn: { variant: 'flat', density: 'comfortable', class: 'text-none', size: 'small' },
    VTextField: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary', bgColor: 'surface-sunken' },
    VNumberInput: { variant: 'outlined', density: 'compact', hideDetails: 'auto', controlVariant: 'stacked', color: 'primary', bgColor: 'surface-sunken' },
    VSelect: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary', bgColor: 'surface-sunken' },
    VAutocomplete: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary', bgColor: 'surface-sunken' },
    VTextarea: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary', bgColor: 'surface-sunken' },
    VCheckbox: { density: 'compact', hideDetails: true, color: 'primary' },
    VSwitch: { density: 'compact', hideDetails: true, color: 'primary', inset: true },
    VSlider: { density: 'compact', hideDetails: true, color: 'primary', thumbSize: 14, trackSize: 4 },
    VBtnToggle: { density: 'compact', variant: 'outlined', divided: true, color: 'primary' },
    VTabs: { density: 'compact', color: 'primary', height: 36 },
    VTab: { class: 'text-none', minWidth: 0 },
    VList: { density: 'compact', bgColor: 'transparent' },
    VListItem: { minHeight: 36, color: 'primary' },
    VTooltip: { location: 'top', openDelay: 300 },
    VMenu: { offset: 6 },
    VDialog: { scrim: 'rgba(10, 12, 16, 0.38)' },
    VCard: { variant: 'flat' },
    VChip: { size: 'small', variant: 'tonal', label: false },
    VDataTable: { density: 'compact', hover: true },
    VProgressLinear: { color: 'primary', height: 3 },
    VSnackbar: { location: 'bottom end', timeout: 3500 },
  },
})
