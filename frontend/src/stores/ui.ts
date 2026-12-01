/**
 * Client-side interface state (Pinia): language, theme, panel layout, map views, the open project (`projectId`, a
 * database project's id) and the study area chosen in it (`activeArea`). A project is never chosen for the user.
 * Server data never lives here (that is Vue Query's cache). Preferences are kept in localStorage; every access
 * is guarded, so the studio works with storage blocked.
 */
import { defineStore } from 'pinia'
import { computed, reactive, ref, watch } from 'vue'

import type { Lang } from '@/i18n'
import { tokens, type ThemeName } from '@/styles/tokens'

export type ThemePreference = ThemeName | 'system'
type PanelId = 'left' | 'right' | 'bottom'

interface PanelState {
  size: number
  collapsed: boolean
}

export interface MapView {
  center: [number, number]
  zoom: number
  pitch: number
  bearing: number
}

const KEY = 'bns-studio.ui.v1'

function load(): Record<string, unknown> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') as Record<string, unknown>
  } catch {
    return {}
  }
}

function persist(value: unknown): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(value))
  } catch {
    /* storage unavailable: preferences last for this session only */
  }
}

export const useUiStore = defineStore('ui', () => {
  const saved = load()
  const lang = ref<Lang>(saved.lang === 'en' ? 'en' : 'ar')
  const themePreference = ref<ThemePreference>(
    saved.theme === 'dark' || saved.theme === 'light' ? saved.theme : 'system',
  )
  const systemDark = ref(typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches)
  if (typeof matchMedia === 'function') {
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => (systemDark.value = e.matches))
  }
  const theme = computed<ThemeName>(() =>
    themePreference.value === 'system' ? (systemDark.value ? 'dark' : 'light') : themePreference.value,
  )

  const defaults: Record<PanelId, PanelState> = {
    left: { size: tokens.panel.left.default, collapsed: false },
    right: { size: tokens.panel.right.default, collapsed: false },
    bottom: { size: tokens.panel.bottom.default, collapsed: false },
  }
  const savedPanels = (saved.panels ?? {}) as Partial<Record<string, Partial<Record<PanelId, PanelState>>>>
  /** Panel sizes per screen ("studio", "study-area", ...), so each screen keeps its own layout. */
  const panels = reactive<Record<string, Record<PanelId, PanelState>>>({})
  for (const [screen, p] of Object.entries(savedPanels)) {
    panels[screen] = { ...structuredClone(defaults), ...p } as Record<PanelId, PanelState>
  }
  /** a screen may ask for its own initial sizes (used until the user resizes) */
  function panel(screen: string, id: PanelId, initial?: Partial<Record<PanelId, number>>): PanelState {
    if (!panels[screen]) {
      const p = structuredClone(defaults)
      for (const [k, v] of Object.entries(initial ?? {})) p[k as PanelId].size = v
      panels[screen] = p
    }
    return panels[screen][id]
  }
  function setPanelSize(screen: string, id: PanelId, size: number): void {
    const limits = tokens.panel[id]
    panel(screen, id).size = Math.round(Math.min(limits.max, Math.max(limits.min, size)))
  }
  function togglePanel(screen: string, id: PanelId): void {
    const p = panel(screen, id)
    p.collapsed = !p.collapsed
  }

  const sceneVersions = reactive<Record<string, string>>({ ...((saved.sceneVersions ?? {}) as Record<string, string>) })
  const mapViews = reactive<Record<string, MapView>>({ ...((saved.mapViews ?? {}) as Record<string, MapView>) })
  const projectId = ref<string | null>(typeof saved.projectId === 'string' ? saved.projectId : null)
  // the area chosen inside the open project (before Task 04, `activeProject` held an area name with no project: it
  // is not carried over, so no area is ever picked for a project the user did not open)
  const activeArea = ref<string | null>(typeof saved.activeArea === 'string' ? saved.activeArea : null)
  const settingsOpen = ref(false)
  const paletteOpen = ref(false)
  const shortcutsOpen = ref(false)

  watch(
    [lang, themePreference, panels, mapViews, sceneVersions, projectId, activeArea],
    () =>
      persist({
        lang: lang.value,
        theme: themePreference.value,
        panels,
        mapViews,
        sceneVersions,
        projectId: projectId.value,
        activeArea: activeArea.value,
      }),
    { deep: true },
  )

  return {
    lang,
    themePreference,
    theme,
    panels,
    panel,
    setPanelSize,
    togglePanel,
    mapViews,
    sceneVersions,
    projectId,
    activeArea,
    settingsOpen,
    paletteOpen,
    shortcutsOpen,
  }
})
