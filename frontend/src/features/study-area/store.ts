/**
 * Study Area client state: the variant shown per area, map display, the drawing tool, the selected building, the
 * outlines drawn in this browser with the backend's measurement of each, the new-area form (an outline or the
 * numeric centre and size), and the screen's undo/redo stack (A1: drawn outlines and observation edits).
 * Drawn outlines stay in this browser; a study area is created from one (or from the numeric entry) through
 * POST /api/v1/study-areas, which saves its enclosing rectangle.
 */
import { defineStore } from 'pinia'
import { markRaw, ref } from 'vue'

import type { GeometryValidation } from '@/api/generated/model'
import type { DrawKind, LonLat, ValidationInput } from '@/features/study-area/geometry'
import { createUndoStack } from '@/features/study-area/history'

export type DrawTool = 'select' | DrawKind

/** Camera state is keyed by the owning project, never by the selected area or a shared screen key. */
export function studyAreaViewKey(projectId: string | null): string {
  return `study-area:${projectId ?? 'none'}`
}

/** the stage sheet's width (px): the four stage names in either language fit side by side from 360 */
export const STAGE_SHEET = { min: 360, max: 520 } as const

/** the study area whose boundary the new-area form was filled with (Projects › New project with this boundary) */
export interface CopySource {
  name: string
  lat: number
  lon: number
  width_m: number
  height_m: number
  margin_m: number
}

/** the form still holds the copied boundary exactly (centre and size typed in, margin unchanged): then the new area
 * is recorded as copied from that area; any edit makes it an entered centre and size */
export function copiedFrom(source: CopySource | null, form: { createFrom: string; numeric: NumericArea; margin: number | null }): string | null {
  if (!source || form.createFrom !== 'numeric') return null
  const n = form.numeric
  const same = n.lat === source.lat && n.lon === source.lon && n.width_m === source.width_m && n.height_m === source.height_m && Number(form.margin) === source.margin_m
  return same ? source.name : null
}

/** the new-area form's centre and size as typed (a cleared field is null: nothing is proposed until it holds a number) */
export interface NumericArea {
  lat: number | null
  lon: number | null
  width_m: number | null
  height_m: number | null
}

/** drawing with the keyboard (issue 12): points placed at the map's centre, the circle's typed radius */
export interface KeyboardDrawing {
  on: boolean
  kind: DrawKind
  points: LonLat[]
  radius_m: number | null
  /** what the last key or button did, announced in the panel (a placed point, an added outline, a refusal) */
  note: { text: string; bad: boolean } | null
}

export interface DrawnShape {
  id: string
  /** display number, "Area n" */
  n: number
  kind: DrawKind
  input: ValidationInput | null
  result: GeometryValidation | null
  pending: boolean
  error: unknown
  /** request counter: an older answer never replaces a newer one */
  rev: number
}

export const useStudyAreaStore = defineStore('studyArea', () => {
  const variantByArea = ref<Record<string, string>>({})
  const fill = ref<'category' | 'height'>('category')
  const view3d = ref(false)
  const tool = ref<DrawTool>('select')
  const tab = ref<'data' | 'draw' | 'dataset' | 'observations'>('data')
  const selectedBuilding = ref<string | null>(null)
  const shapes = ref<DrawnShape[]>([])
  const selectedShape = ref<string | null>(null)
  const nextN = ref(1)
  /** undo/redo of this screen: drawn outlines and observation edits, in the order they were made */
  const history = markRaw(createUndoStack()) // raw: its refs stay refs (a reactive store would unwrap them)
  /** the new-area form: from the selected outline, or a centre and size typed in (keyboard alternative) */
  const createFrom = ref<'outline' | 'numeric'>('numeric')
  const numeric = ref<NumericArea>({ lat: null, lon: null, width_m: null, height_m: null })
  const margin = ref<number | null>(150)
  const kbd = ref<KeyboardDrawing>({ on: false, kind: 'rectangle', points: [], radius_m: 300, note: null })
  const newName = ref('')
  const newDisplayName = ref('')
  const newDescription = ref('')
  /** set when another screen opens the new-area form (Projects › New project); the form scrolls in, focuses its name
   * field and clears it */
  const createPending = ref(false)
  /** the boundary "New project with this boundary" put into the form: recorded as a copy only while unchanged */
  const copySource = ref<CopySource | null>(null)

  function upsertShape(id: string, kind: DrawKind, input: ValidationInput | null): DrawnShape {
    let s = shapes.value.find((x) => x.id === id)
    if (!s) {
      shapes.value.push({ id, n: nextN.value++, kind, input, result: null, pending: false, error: null, rev: 0 })
      s = shapes.value[shapes.value.length - 1]!
    } else {
      s.input = input
    }
    return s
  }

  function removeShapes(ids: string[]): void {
    shapes.value = shapes.value.filter((s) => !ids.includes(s.id))
    if (selectedShape.value && ids.includes(selectedShape.value)) selectedShape.value = null
    // no outline is left to create from: the form shows the entered centre and size again
    if (createFrom.value === 'outline' && !shapes.value.length) createFrom.value = 'numeric'
  }

  /** an outline was just finished (pointer or keyboard drawing): it is selected and becomes the new area's source */
  function outlineFinished(id: string): void {
    selectedShape.value = id
    createFrom.value = 'outline'
  }

  /** Drafts and undo actions are not transferable between projects. Saved areas remain on the server. */
  function resetDraft(): void {
    shapes.value = []
    selectedShape.value = null
    selectedBuilding.value = null
    nextN.value = 1
    tool.value = 'select'
    tab.value = 'data'
    createFrom.value = 'numeric'
    numeric.value = { lat: null, lon: null, width_m: null, height_m: null }
    margin.value = 150
    newName.value = ''
    newDisplayName.value = ''
    newDescription.value = ''
    createPending.value = false
    copySource.value = null
    kbd.value = { on: false, kind: 'rectangle', points: [], radius_m: 300, note: null }
    history.clear()
  }

  return {
    resetDraft,
    variantByArea,
    fill,
    view3d,
    tool,
    tab,
    selectedBuilding,
    shapes,
    selectedShape,
    history,
    createFrom,
    numeric,
    margin,
    newName,
    newDisplayName,
    newDescription,
    createPending,
    copySource,
    kbd,
    upsertShape,
    removeShapes,
    outlineFinished,
  }
})
