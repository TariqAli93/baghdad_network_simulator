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
import type { DrawKind, ValidationInput } from '@/features/study-area/geometry'
import { createUndoStack } from '@/features/study-area/history'

export type DrawTool = 'select' | DrawKind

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
export function copiedFrom(source: CopySource | null, form: { createFrom: string; numeric: { lat: number; lon: number; width_m: number; height_m: number }; margin: number }): string | null {
  if (!source || form.createFrom !== 'numeric') return null
  const n = form.numeric
  const same = n.lat === source.lat && n.lon === source.lon && n.width_m === source.width_m && n.height_m === source.height_m && Number(form.margin) === source.margin_m
  return same ? source.name : null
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
  const numeric = ref({ lat: 33.328, lon: 44.4085, width_m: 1000, height_m: 1000 })
  const margin = ref(150)
  const newName = ref('')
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
  }

  return {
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
    newDescription,
    createPending,
    copySource,
    upsertShape,
    removeShapes,
  }
})
