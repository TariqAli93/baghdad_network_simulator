<script setup lang="ts">
/**
 * Direction A — "Instrument" of the Phase 7 Simulation Studio prototype (docs/web-studio/phase7-direction-a.md): its
 * palettes as the Vuetify themes proto-a-light|dark, its texts (protoA.*), its fonts and primitives, and Vuetify
 * component defaults for this direction only (a defaults provider at this root, never global).
 */
import '@fontsource/ibm-plex-mono/latin-500.css'
import './instrument.css'

import { defineAsyncComponent } from 'vue'

import { useDirectionMessages, useDirectionTheme } from '../kit'
import ar from './locales/ar.json'
import en from './locales/en.json'
import StudioA from './StudioA.vue'
import { palettes } from './tokens'

defineProps<{ page: 'studio' | 'system' }>()
useDirectionTheme('a', palettes)
useDirectionMessages('protoA', { ar, en })

const SystemA = defineAsyncComponent(() => import('./system/SystemPage.vue'))

/** flat, compact, borders instead of shadows: the direction's defaults for the Vuetify components it uses */
const defaults = {
  global: { ripple: false },
  VMenu: { offset: 2, transition: false },
  VDialog: { scrim: 'rgba(0,0,0,0.45)', transition: false },
  VTooltip: { location: 'bottom', openDelay: 300 },
  VBtn: { variant: 'outlined', density: 'compact', rounded: 0, size: 'small', class: 'text-none' },
  VTextField: { variant: 'outlined', density: 'compact', hideDetails: 'auto', rounded: 0 },
  VSelect: { variant: 'outlined', density: 'compact', hideDetails: 'auto', rounded: 0 },
  VCard: { variant: 'flat', rounded: 0, color: 'surface-bright' },
  VList: { density: 'compact', bgColor: 'surface-bright' },
  VChip: { size: 'x-small', variant: 'outlined', rounded: 0, label: true },
  VSnackbar: { location: 'bottom end', timeout: 4000, rounded: 0 },
}
</script>

<template>
  <v-defaults-provider :defaults="defaults">
    <SystemA v-if="page === 'system'" />
    <StudioA v-else />
  </v-defaults-provider>
</template>
