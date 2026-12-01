import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { studyAreaViewKey, useStudyAreaStore } from '@/features/study-area/store'

describe('study-area store: the source of a new area', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('starts from the entered centre and size', () => {
    expect(useStudyAreaStore().createFrom).toBe('numeric')
  })

  it('makes a finished outline the source of the new area and selects it', () => {
    const store = useStudyAreaStore()
    store.upsertShape('a', 'polygon', null)
    store.outlineFinished('a')
    expect(store.createFrom).toBe('outline')
    expect(store.selectedShape).toBe('a')
  })

  it('keeps the numeric entry available after an outline was finished', () => {
    const store = useStudyAreaStore()
    store.upsertShape('a', 'rectangle', null)
    store.outlineFinished('a')
    store.createFrom = 'numeric'
    expect(store.createFrom).toBe('numeric')
  })

  it('returns to the entered centre and size when the outline it used is deleted', () => {
    const store = useStudyAreaStore()
    store.upsertShape('a', 'polygon', null)
    store.outlineFinished('a')
    store.removeShapes(['a'])
    expect(store.createFrom).toBe('numeric')
  })
})


describe('project-scoped study area drafts and camera keys', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('keeps cameras apart even when projects have no study area', () => {
    expect(studyAreaViewKey('first')).not.toBe(studyAreaViewKey('second'))
    expect(studyAreaViewKey(null)).not.toBe(studyAreaViewKey('first'))
  })

  it('clears unsaved geometry, numeric inputs and undo history when switching projects', () => {
    const store = useStudyAreaStore()
    store.newName = 'first_area'
    store.numeric = { lat: 33.3, lon: 44.4, width_m: 600, height_m: 500 }
    store.upsertShape('a', 'rectangle', null)
    store.outlineFinished('a')
    store.history.push({ label: 'draw', undo: () => {}, redo: () => {} })
    store.resetDraft()
    expect(store.newName).toBe('')
    expect(store.shapes).toEqual([])
    expect(store.selectedShape).toBeNull()
    expect(store.numeric).toEqual({ lat: null, lon: null, width_m: null, height_m: null })
    expect(store.history.canUndo.value).toBe(false)
  })
})
