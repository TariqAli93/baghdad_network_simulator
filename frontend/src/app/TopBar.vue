<script setup lang="ts">
/**
 * The top bar (Atlas): where you are — the screen (h1) and the project it works on, a link to the project register —
 * then the screen's own toolbar (screens teleport it into #screen-toolbar), and at the end the one job status of the
 * studio, the command palette, the interface language and the theme. Nothing here repeats the status line.
 */
import { FolderOpen, Moon, Search, Sun } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'

import JobStatus from '@/app/JobStatus.vue'
import { SCREENS } from '@/app/screens'
import Segmented from '@/components/Segmented.vue'
import { useActiveProject, useProjectAreas } from '@/features/projects/scope'
import { defaultArea } from '@/features/projects/util'
import type { Lang } from '@/i18n'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const ui = useUiStore()

const screen = computed(() => SCREENS.find((s) => route.path.startsWith(s.path)))
// the open project and the study area chosen in it (never a default)
const { project: openProject } = useActiveProject()
const areas = useProjectAreas({ staleTime: 60_000 })
const project = computed(() => (ui.projectId ? (openProject.data.value?.name ?? null) : null))
const area = computed(() => defaultArea(areas.data.value ?? [], ui.activeArea)?.name ?? null)
const languages = [
  { value: 'ar' as Lang, label: 'ع', title: 'العربية' },
  { value: 'en' as Lang, label: 'EN', title: 'English' },
]
</script>

<template>
  <header class="top">
    <div class="top__where">
      <h1 class="top__screen">{{ screen ? t(`nav.${screen.key}`) : t('app.name') }}</h1>
      <RouterLink
        to="/projects"
        class="top__project"
        :title="project ? t('shell.project.open', { name: project }) : t('shell.project.choose')"
        data-testid="shell-project"
      >
        <FolderOpen :size="13" aria-hidden="true" class="top__project-icon" />
        <span class="tw:sr-only">{{ t('shell.project.label') }}:</span>
        <template v-if="project">
          <bdi dir="auto" class="top__project-name" data-testid="shell-project-name">{{ project }}</bdi>
          <template v-if="area"><span aria-hidden="true">·</span><bdi dir="ltr" class="top__project-name mono" data-testid="shell-project-area">{{ area }}</bdi></template>
        </template>
        <span v-else class="top__project-name">{{ t('shell.project.none') }}</span>
      </RouterLink>
    </div>
    <!-- each screen teleports its own context toolbar here -->
    <div id="screen-toolbar" class="top__toolbar" />
    <div class="top__end">
      <JobStatus />
      <button type="button" class="top__search" :aria-label="`${t('shell.top.search')} (Ctrl+K)`" :title="t('palette.placeholder')" @click="ui.paletteOpen = true">
        <Search :size="15" aria-hidden="true" />
        <span class="top__search-text">{{ t('shell.top.search') }}</span>
        <kbd class="at-kbd top__search-kbd">Ctrl K</kbd>
      </button>
      <Segmented v-model="ui.lang" :options="languages" :label="t('shell.top.language')" size="sm" class="top__lang" />
      <button
        type="button"
        class="at-icon"
        :aria-label="ui.theme === 'dark' ? t('shell.top.toLight') : t('shell.top.toDark')"
        :title="t('palette.toggleTheme')"
        data-testid="toggle-theme"
        @click="ui.themePreference = ui.theme === 'dark' ? 'light' : 'dark'"
      >
        <Sun v-if="ui.theme === 'dark'" :size="17" />
        <Moon v-else :size="17" />
      </button>
    </div>
  </header>
</template>

<style scoped>
.top {
  display: flex;
  align-items: center;
  gap: 12px;
  min-inline-size: 0;
  padding-inline: 4px 10px;
}
.top__where {
  display: grid;
  flex: none;
  gap: 0;
  min-inline-size: 0;
  max-inline-size: 260px;
}
.top__screen {
  overflow: hidden;
  font-size: 0.9375rem;
  line-height: 1.3;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  white-space: nowrap;
  text-overflow: ellipsis;
}
.top__project {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-inline-size: 0;
  max-inline-size: 100%;
  justify-self: start;
  border-radius: 4px;
  font-size: 0.75rem;
  line-height: 1.35;
  color: rgb(var(--v-theme-ink-3));
  text-decoration: none;
}
.top__project:hover {
  color: rgb(var(--v-theme-ink));
  text-decoration: underline;
  text-underline-offset: 2px;
}
.top__project-icon {
  flex: none;
}
.top__project-name {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.top__toolbar {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.top__end {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
}
.top__search {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  block-size: 32px;
  padding-inline: 10px 6px;
  border-radius: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
  transition: box-shadow 120ms ease-out, color 120ms ease-out;
}
.top__search:hover {
  color: rgb(var(--v-theme-ink));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-ink-2));
}
.top__lang {
  flex: none;
}
/* narrow windows: the palette button keeps its icon and shortcut, the screen's toolbar the room */
@media (max-width: 1599.98px) {
  .top__search-text {
    position: absolute;
    inline-size: 1px;
    block-size: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  .top__search {
    padding-inline: 8px;
  }
}
@media (max-width: 1439.98px) {
  .top__search-kbd {
    display: none;
  }
  .top__where {
    max-inline-size: 200px;
  }
}
</style>
