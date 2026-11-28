import 'vuetify/styles'

import { createVuetify, type ThemeDefinition } from 'vuetify'
import { ar, en } from 'vuetify/locale'

import { palettes, type ThemeName } from '@/styles/tokens'

import { aliases, lucide } from './icons'

function theme(name: ThemeName): ThemeDefinition {
  return { dark: name === 'dark', colors: { ...palettes[name] } }
}

/**
 * Component defaults give the studio its density and shape; templates do not restyle Vuetify internals.
 * Engineering density: compact controls, outlined fields, flat buttons, borders instead of shadows.
 */
export const vuetify = createVuetify({
  theme: { defaultTheme: 'light', themes: { light: theme('light'), dark: theme('dark') } },
  locale: { locale: 'ar', fallback: 'en', messages: { ar, en }, rtl: { ar: true, en: false } },
  icons: { defaultSet: 'lucide', aliases, sets: { lucide } },
  defaults: {
    global: { ripple: false },
    VBtn: { variant: 'flat', density: 'comfortable', rounded: 'sm', class: 'text-none', size: 'small' },
    VTextField: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary' },
    VNumberInput: { variant: 'outlined', density: 'compact', hideDetails: 'auto', controlVariant: 'stacked' },
    VSelect: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary' },
    VAutocomplete: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary' },
    VTextarea: { variant: 'outlined', density: 'compact', hideDetails: 'auto', color: 'primary' },
    VCheckbox: { density: 'compact', hideDetails: true, color: 'primary' },
    VSwitch: { density: 'compact', hideDetails: true, color: 'primary', inset: false },
    VSlider: { density: 'compact', hideDetails: true, color: 'primary', thumbSize: 12, trackSize: 3 },
    VBtnToggle: { density: 'compact', variant: 'outlined', divided: true, rounded: 'sm', color: 'primary' },
    VTabs: { density: 'compact', color: 'primary', height: 34 },
    VTab: { class: 'text-none', minWidth: 0 },
    VList: { density: 'compact', bgColor: 'transparent' },
    VListItem: { rounded: 'sm' },
    VTooltip: { location: 'bottom', openDelay: 350 },
    VMenu: { offset: 4 },
    VDialog: { scrim: 'rgba(0,0,0,0.32)' },
    VCard: { variant: 'flat', rounded: 'md' },
    VChip: { size: 'x-small', variant: 'tonal', rounded: 'sm', label: true },
    VDataTable: { density: 'compact', hover: true },
    VProgressLinear: { color: 'primary', height: 3 },
    VSnackbar: { location: 'bottom end', timeout: 3500 },
  },
})
