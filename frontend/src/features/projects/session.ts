/**
 * Opening, switching and closing a project, and saving what was open in it (project-driven Task 04).
 *
 * Opening records the opening on the server (POST /projects/{id}/open) and restores the project's saved state: the
 * study area only when it still belongs to the project, the experiment only when it is one of the project's. Switching
 * closes whatever the Studio had open (an experiment of another project never stays on screen); the caller confirms
 * first when the Studio holds unsaved edits (`hasUnsavedEdits`). While a project is open, the screen, the chosen area
 * and the open experiment are saved to it (PUT /projects/{id}/state, debounced). A project that no longer exists
 * (404) is closed.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import type { ProjectSummary } from '@/api/generated/model'
import { openProject as openOnServer, saveProjectState } from '@/api/generated/projects/projects'
import { ApiError } from '@/api/http'
import { scopeNames, useActiveProject } from '@/features/projects/scope'
import { studyAreaViewKey, useStudyAreaStore } from '@/features/study-area/store'
import type { MapView } from '@/stores/ui'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

export const STATE_DEBOUNCE_MS = 800
const SCREENS = new Set(['studyArea', 'studio', 'planning', 'analysis', 'roadmap', 'reports'])

/** the state saved for a project: the screen, the chosen area and the open experiment (names, or null) */
export function stateOf(screen: unknown, area: string | null, experiment: string | null, view?: MapView): Record<string, string | null> {
  const name = typeof screen === 'string' && SCREENS.has(screen) ? screen : null
  return { screen: name, area, experiment, ...(view ? { view: JSON.stringify(view) } : {}) }
}

/** The existing project state stores short strings. Reject corrupt or out-of-range saved cameras. */
export function restoredMapView(value: string | null | undefined): MapView | undefined {
  if (!value) return undefined
  try {
    const v = JSON.parse(value) as MapView | null
    if (!v || !Array.isArray(v.center) || v.center.length !== 2) return undefined
    const [lon, lat] = v.center
    if (![lon, lat, v.zoom, v.pitch, v.bearing].every(Number.isFinite)) return undefined
    if (lon < -180 || lon > 180 || lat < -85.051129 || lat > 85.051129 || v.zoom < 0 || v.zoom > 24 || v.pitch < 0 || v.pitch > 70) return undefined
    return { center: [lon, lat], zoom: v.zoom, pitch: v.pitch, bearing: v.bearing }
  } catch {
    return undefined
  }
}

/** what to restore from a project's saved state: only what still belongs to the project */
export function restorable(project: Pick<ProjectSummary, 'state' | 'study_areas'>): { area: string | null; screen: string | null } {
  const state = project.state ?? {}
  const names = scopeNames(project, true) ?? new Set<string>()
  const area = state.area && names.has(state.area) ? state.area : null
  const screen = state.screen && SCREENS.has(state.screen) ? state.screen : null
  return { area, screen }
}

export function useProjectSession() {
  const ui = useUiStore()
  const studio = useStudioStore()
  const areaStore = useStudyAreaStore()
  const qc = useQueryClient()
  const router = useRouter()

  function closeStudio(): void {
    studio.experimentId = null
    studio.runId = null
    studio.config = null
    studio.saved = null
  }

  const hasUnsavedEdits = () => studio.dirty

  /** open (or switch to) a project; `go` also navigates to the screen it was left on */
  async function open(id: string, go = false): Promise<ProjectSummary> {
    const project = await openOnServer(id)
    if (ui.projectId !== id) {
      closeStudio()
      areaStore.resetDraft()
      const key = studyAreaViewKey(id)
      const view = restoredMapView(project.state?.view)
      if (!ui.mapViews[key] && view) ui.mapViews[key] = view
    }
    ui.projectId = id
    const { area, screen } = restorable(project)
    ui.activeArea = area
    qc.setQueryData(['api', 'v1', 'projects', id], (old: unknown) => (old ? { ...(old as object), ...project } : old))
    void qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })
    if (go && screen) await router.push({ name: screen })
    return project
  }

  function close(): void {
    closeStudio()
    areaStore.resetDraft()
    ui.projectId = null
    ui.activeArea = null
  }

  return { open, close, hasUnsavedEdits }
}

/** installed once in the shell: saves the open project's state and closes a project that no longer exists */
export function installProjectSession(): void {
  const ui = useUiStore()
  const studio = useStudioStore()
  const route = useRoute()
  const { project, activeNames } = useActiveProject()
  watch([activeNames, () => ui.activeArea], ([names, area]) => {
    if (names && area && !names.has(area)) ui.activeArea = null
  })
  let timer: ReturnType<typeof setTimeout> | undefined
  let last = ''

  watch(
    () => [ui.projectId, route.name, ui.activeArea, studio.experimentId, ui.mapViews[studyAreaViewKey(ui.projectId)]] as const,
    ([id, screen, area, experiment, view]) => {
      if (timer) clearTimeout(timer)
      if (!id) return
      const state = stateOf(screen, area, experiment, view)
      const key = JSON.stringify([id, state])
      if (key === last) return
      timer = setTimeout(() => {
        last = key
        saveProjectState(id, { state }).catch(() => {
          last = ''                                       // retried with the next change
        })
      }, STATE_DEBOUNCE_MS)
    },
  )
  watch(
    () => project.error.value,
    (e) => {
      if (e instanceof ApiError && e.status === 404) {
        ui.projectId = null
        ui.activeArea = null
      }
    },
  )
}
