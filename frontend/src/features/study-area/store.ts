/**
 * Study Area client state: the variant shown per area, map display, the drawing tool, the selected building and
 * the outlines drawn in this browser with the backend's measurement of each. Prototype: drawn outlines are not
 * saved (study-area creation, building fetch and scene build arrive in phase 3).
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import type { GeometryValidation } from '@/api/generated/model'
import type { DrawKind, ValidationInput } from '@/features/study-area/geometry'

export type DrawTool = 'select' | DrawKind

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
  const tab = ref<'data' | 'draw'>('data')
  const selectedBuilding = ref<string | null>(null)
  const shapes = ref<DrawnShape[]>([])
  const selectedShape = ref<string | null>(null)
  const nextN = ref(1)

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

  return { variantByArea, fill, view3d, tool, tab, selectedBuilding, shapes, selectedShape, upsertShape, removeShapes }
})
