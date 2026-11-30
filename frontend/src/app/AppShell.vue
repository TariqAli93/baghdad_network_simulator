<script setup lang="ts">
/**
 * The studio's shell in Atlas (docs/web-studio/design-system.md §6): a frame on the limestone ground — the screen
 * index at the reading start (NavRail), the top bar (screen and project, the screen's own toolbar, the one job
 * status, commands, language, theme) and the status line (server, live updates, engine, the screen's facts) — around
 * the content layer, where the map runs edge to edge or a content screen lays its sheets (Folio). The map gets the
 * largest area: 76 px of index, 48 px of top bar, 26 px of status line.
 */
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import CommandPalette from '@/app/CommandPalette.vue'
import NavRail from '@/app/NavRail.vue'
import SettingsDialog from '@/app/SettingsDialog.vue'
import ShortcutsDialog from '@/app/ShortcutsDialog.vue'
import StatusBar from '@/app/StatusBar.vue'
import TopBar from '@/app/TopBar.vue'
import { SCREENS } from '@/app/screens'
import { useShortcuts } from '@/composables/shortcuts'
import { installProjectSession } from '@/features/projects/session'
import { useUiStore } from '@/stores/ui'
import { tokens } from '@/styles/tokens'

const ui = useUiStore()
installProjectSession()
const router = useRouter()
const { t } = useI18n()

/** the skip link: past the index and the top bar to the screen (WCAG 2.4.1) */
function skipToScreen(): void {
  const main = document.getElementById('screen')
  if (!main) return
  // focusable from a script only while it is the skip link's target (a click elsewhere never focuses the screen)
  main.setAttribute('tabindex', '-1')
  main.focus()
  main.addEventListener('blur', () => main.removeAttribute('tabindex'), { once: true })
}
const frame = { '--shell-rail': `${tokens.panel.rail}px`, '--shell-top': `${tokens.panel.topbar}px`, '--shell-status': `${tokens.panel.statusbar}px` }

useShortcuts([
  { keys: 'ctrl+k', inInputs: true, run: () => (ui.paletteOpen = !ui.paletteOpen) },
  { keys: 'shift+?, ctrl+/', run: () => (ui.shortcutsOpen = true) },
  ...SCREENS.map((s) => ({ keys: `alt+digit${s.n}`, run: () => void router.push(s.path) })),
])
</script>

<template>
  <div class="shell" :style="frame">
    <a href="#screen" class="shell__skip" @click.prevent="skipToScreen">{{ t('shell.skip') }}</a>
    <NavRail class="shell__rail" />
    <TopBar class="shell__top" />
    <main id="screen" class="shell__main">
      <RouterView v-slot="{ Component }">
        <KeepAlive :max="3">
          <component :is="Component" />
        </KeepAlive>
      </RouterView>
    </main>
    <StatusBar class="shell__status" />
    <CommandPalette />
    <SettingsDialog />
    <ShortcutsDialog />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: var(--shell-rail) minmax(0, 1fr);
  grid-template-rows: var(--shell-top) minmax(0, 1fr) var(--shell-status);
  grid-template-areas:
    'rail top'
    'rail main'
    'rail status';
  block-size: 100dvh;
  inline-size: 100%;
  overflow: hidden;
  background: rgb(var(--v-theme-background));
}
.shell__rail {
  grid-area: rail;
}
/* first in the focus order, shown only while focused */
.shell__skip {
  position: fixed;
  z-index: 3000;
  inset-block-start: 8px;
  inset-inline-start: 8px;
  padding: 8px 14px;
  border-radius: 8px;
  font-weight: 600;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
  box-shadow: var(--bns-elev-2);
  translate: 0 -200%;
}
.shell__skip:focus-visible {
  translate: 0 0;
}
.shell__top {
  grid-area: top;
}
/* the content layer: a plate set into the frame, its corner at the index and the top bar rounded (as a Windows 11
   navigation view); the map is clipped to it */
.shell__main {
  position: relative;
  grid-area: main;
  min-block-size: 0;
  min-inline-size: 0;
  overflow: hidden;
  border-start-start-radius: 12px;
  background: rgb(var(--v-theme-map-background));
}
/* the plate's hairline, drawn above the content (a map canvas would cover a border or an inset shadow) */
.shell__main::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 20;
  border-block-start: 1px solid rgb(var(--v-theme-border-strong));
  border-inline-start: 1px solid rgb(var(--v-theme-border-strong));
  border-start-start-radius: 12px;
  pointer-events: none;
}
.shell__status {
  grid-area: status;
}
</style>
