import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'

import { useStudyAreaStore } from '@/features/study-area/store'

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
