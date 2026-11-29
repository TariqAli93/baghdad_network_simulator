<script setup lang="ts">
/**
 * Direction B — "Atlas" of the Phase 7 Simulation Studio prototype (docs/web-studio/phase7-direction-b.md):
 * /prototype/b is the studio, /prototype/b/system the design-system overview. Registers the direction's palettes as
 * Vuetify themes (kit.ts), merges its texts, gives its Vuetify components their defaults (never globally), and puts
 * the direction's root type settings on <html> while it is open (atlas.css; removed when it closes).
 */
import { defineAsyncComponent, onBeforeUnmount, onMounted, watch } from 'vue'

import { useUiStore } from '@/stores/ui'

import { useDirectionMessages, useDirectionTheme } from '../kit'
import './atlas.css'
import ar from './locales/ar.json'
import en from './locales/en.json'
import { atlasPalettes } from './tokens'

defineProps<{ page: 'studio' | 'system' }>()
useDirectionTheme('b', atlasPalettes)
useDirectionMessages('protoB', { ar, en })

const AtlasStudio = defineAsyncComponent(() => import('./studio/AtlasStudio.vue'))
const AtlasSystem = defineAsyncComponent(() => import('./system/AtlasSystem.vue'))

const ui = useUiStore()
onMounted(() => document.documentElement.classList.add('b-atlas'))
onBeforeUnmount(() => document.documentElement.classList.remove('b-atlas', 'b-swap'))
// no colour transition fires while the theme switches (every colour would animate at once)
watch(
  () => ui.theme,
  () => {
    const html = document.documentElement
    html.classList.add('b-swap')
    requestAnimationFrame(() => requestAnimationFrame(() => html.classList.remove('b-swap')))
  },
)

/** Vuetify defaults for this direction only: Windows-like toggles, quiet lists, level-2 overlays from atlas.css */
const defaults = {
  global: { ripple: false },
  VList: { density: 'compact', bgColor: 'transparent' },
  VListItem: { rounded: 'lg', minHeight: 36, color: 'primary' },
  VMenu: { offset: 6 },
  VTooltip: { location: 'top', openDelay: 300 },
  VDialog: { scrim: 'rgba(10, 12, 16, 0.38)' },
  VSwitch: { color: 'primary', density: 'compact', hideDetails: true, inset: true },
  VSlider: { color: 'primary', density: 'compact', hideDetails: true, thumbSize: 14, trackSize: 4 },
}
</script>

<template>
  <v-defaults-provider :defaults="defaults">
    <AtlasSystem v-if="page === 'system'" />
    <AtlasStudio v-else />
  </v-defaults-provider>
</template>
