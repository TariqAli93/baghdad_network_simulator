/**
 * Recording building observations (A12) with undo and redo (A1).
 *
 * One observation per building and area: saving a building that has one updates it (optimistic revision), else
 * creates it; removing deletes it. Every change is an operation on the undo stack whose inverse is a server call:
 * undoing a creation deletes, undoing an update writes the earlier values back, undoing a removal records the
 * values again. The current id and revision of each building's observation are kept in `handles`, so an undo
 * acts on what the server holds now (an observation changed elsewhere answers 409 and the stack stays).
 *
 * Observations never change the scene's recorded heights; they enter a dataset only through "apply" (a new
 * observation file and a new variant).
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { areaApi, valuesOf, type Observation, type ObservationValues } from '@/features/study-area/api'
import { createUndoStack, type UndoStack } from '@/features/study-area/history'
import { useStudyAreaStore } from '@/features/study-area/store'

export interface ObservationApi {
  create(area: string, body: ObservationValues & { building_id: string; variant: string }): Promise<Observation>
  update(area: string, id: string, body: ObservationValues & { revision: number }): Promise<Observation>
  remove(area: string, id: string, revision: number): Promise<void>
}

const serverApi: ObservationApi = {
  create: (area, body) => areaApi.createObservation(area, body),
  update: (area, id, body) => areaApi.updateObservation(area, id, body),
  remove: (area, id, revision) => areaApi.deleteObservation(area, id, revision),
}

interface Handle {
  id: string
  revision: number
}

/** the editor without Pinia (tests give it a fake server) */
export function createObservationEditor(api: ObservationApi, stack: UndoStack = createUndoStack()) {
  /** called after every server change (the screen refreshes its observation lists) */
  let changed: () => void = () => {}
  const handles = new Map<string, Handle | null>()
  const area = ref<string | null>(null)
  const variant = ref<string | null>(null)

  function track(o: Observation | null, building: string): Observation | null {
    handles.set(building, o ? { id: o.id, revision: o.revision } : null)
    return o
  }
  /** remember what the server returned in a list (keeps undo working on the latest revision) */
  function sync(list: Observation[]): void {
    const present = new Set(list.map((o) => o.building_id))
    for (const o of list) track(o, o.building_id)
    for (const b of handles.keys()) if (!present.has(b)) handles.set(b, null)
  }
  function open(a: string, v: string): void {
    if (area.value !== a) {
      stack.clear()
      handles.clear()
    }
    area.value = a
    variant.value = v
  }

  function need(): { a: string; v: string } {
    if (!area.value || !variant.value) throw new Error('no study area is open')
    return { a: area.value, v: variant.value }
  }
  async function doCreate(building: string, values: ObservationValues): Promise<Observation> {
    const { a, v } = need()
    const o = await api.create(a, { ...values, building_id: building, variant: v })
    track(o, building)
    changed()
    return o
  }
  async function doUpdate(building: string, values: ObservationValues): Promise<Observation> {
    const { a } = need()
    const h = handles.get(building)
    if (!h) throw new Error(`no observation of ${building}`)
    const o = await api.update(a, h.id, { ...values, revision: h.revision })
    track(o, building)
    changed()
    return o
  }
  async function doRemove(building: string): Promise<void> {
    const { a } = need()
    const h = handles.get(building)
    if (!h) throw new Error(`no observation of ${building}`)
    await api.remove(a, h.id, h.revision)
    track(null, building)
    changed()
  }

  /** save the building's observation: an update when it has one, else a creation (undoable) */
  async function save(building: string, values: ObservationValues, current: Observation | null): Promise<Observation> {
    if (current) track(current, building)
    const before = current ? valuesOf(current) : null
    const after = valuesOf(values)
    const o = before ? await doUpdate(building, after) : await doCreate(building, after)
    stack.push(
      before
        ? { label: `update ${building}`, undo: async () => void (await doUpdate(building, before)), redo: async () => void (await doUpdate(building, after)) }
        : { label: `observe ${building}`, undo: () => doRemove(building), redo: async () => void (await doCreate(building, after)) },
    )
    return o
  }

  /** remove the building's observation (undoable: undo records the same values again) */
  async function remove(building: string, current: Observation): Promise<void> {
    track(current, building)
    const before = valuesOf(current)
    await doRemove(building)
    stack.push({ label: `remove ${building}`, undo: async () => void (await doCreate(building, before)), redo: () => doRemove(building) })
  }

  function onChange(fn: () => void): void {
    changed = fn
  }

  return { area, variant, stack, handles, open, sync, save, remove, onChange }
}

/** the screen's editor; its operations share the screen's undo stack with the drawn outlines */
export const useObservationStore = defineStore('studyAreaObservations', () => {
  const e = createObservationEditor(serverApi, useStudyAreaStore().history)
  return { area: e.area, variant: e.variant, stack: e.stack, open: e.open, sync: e.sync, save: e.save, remove: e.remove, onChange: e.onChange }
})
