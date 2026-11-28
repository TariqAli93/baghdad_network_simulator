<script setup lang="ts">
import { useRouter } from 'vue-router'

import CommandPalette from '@/app/CommandPalette.vue'
import NavRail from '@/app/NavRail.vue'
import SettingsDialog from '@/app/SettingsDialog.vue'
import ShortcutsDialog from '@/app/ShortcutsDialog.vue'
import StatusBar from '@/app/StatusBar.vue'
import TopBar from '@/app/TopBar.vue'
import { SCREENS } from '@/app/screens'
import { useShortcuts } from '@/composables/shortcuts'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const router = useRouter()

useShortcuts([
  { keys: 'ctrl+k', inInputs: true, run: () => (ui.paletteOpen = !ui.paletteOpen) },
  { keys: 'shift+?, ctrl+/', run: () => (ui.shortcutsOpen = true) },
  ...SCREENS.map((s) => ({ keys: `alt+digit${s.n}`, run: () => void router.push(s.path) })),
])
</script>

<template>
  <div class="shell tw:grid tw:h-dvh tw:w-full tw:overflow-hidden tw:bg-bg">
    <NavRail class="shell__rail" />
    <TopBar class="shell__top" />
    <main class="shell__main tw:relative tw:min-h-0 tw:min-w-0 tw:overflow-hidden">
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
  grid-template-columns: 56px minmax(0, 1fr);
  grid-template-rows: 44px minmax(0, 1fr) 24px;
  grid-template-areas:
    'rail top'
    'rail main'
    'rail status';
}
.shell__rail {
  grid-area: rail;
}
.shell__top {
  grid-area: top;
}
.shell__main {
  grid-area: main;
}
.shell__status {
  grid-area: status;
}
</style>
