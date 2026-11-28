import { describe, expect, it } from 'vitest'

import { keysFor } from '@/api/events'
import type { Observation, ObservationValues } from '@/features/study-area/api'
import { createUndoStack } from '@/features/study-area/history'
import { createObservationEditor, type ObservationApi } from '@/features/study-area/observations'

/** a server that keeps observations by id with revisions, and answers 409 for a stale revision */
function fakeServer() {
  const rows = new Map<string, Observation>()
  let n = 0
  const calls: string[] = []
  const api: ObservationApi = {
    async create(area, body) {
      calls.push(`create ${body.building_id}`)
      if ([...rows.values()].some((o) => o.building_id === body.building_id)) throw Object.assign(new Error('exists'), { status: 409 })
      const values: ObservationValues = { method_class: body.method_class, height_m: body.height_m, storeys: body.storeys, uncertainty_m: body.uncertainty_m, method: body.method ?? '', source: body.source, note: body.note, observer: body.observer, observed_at: body.observed_at }
      const building_id = body.building_id
      const o: Observation = { ...values, id: `obs-${++n}`, area, building_id, priority: null, status: 'recorded', category: null, resulting_height_m: values.height_m, created_at: '', revision: 1, photo_artifact_id: null }
      rows.set(o.id, o)
      return o
    },
    async update(_area, id, body) {
      calls.push(`update ${id}@${body.revision}`)
      const o = rows.get(id)
      if (!o || o.revision !== body.revision) throw Object.assign(new Error('revision_conflict'), { status: 409 })
      const next = { ...o, ...body, revision: o.revision + 1 }
      rows.set(id, next)
      return next
    },
    async remove(_area, id, revision) {
      calls.push(`delete ${id}@${revision}`)
      const o = rows.get(id)
      if (!o || o.revision !== revision) throw Object.assign(new Error('revision_conflict'), { status: 409 })
      rows.delete(id)
    },
  }
  const of = (building: string) => [...rows.values()].find((o) => o.building_id === building) ?? null
  return { api, rows, calls, of }
}

const measured = (h: number): ObservationValues => ({ method_class: 'measured', height_m: h, storeys: null, uncertainty_m: 0.5, method: 'tape measure', source: 'tape', note: '', observer: 'T', observed_at: '2026-11-28' })

describe('the undo stack', () => {
  it('undoes and redoes in order and clears the redo side on a new operation', async () => {
    const log: string[] = []
    const s = createUndoStack()
    s.push({ label: 'a', undo: () => void log.push('undo a'), redo: () => void log.push('redo a') })
    s.push({ label: 'b', undo: () => void log.push('undo b'), redo: () => void log.push('redo b') })
    expect(await s.undo()).toBe(true)
    expect(await s.undo()).toBe(true)
    expect(await s.undo()).toBe(false)
    expect(await s.redo()).toBe(true)
    expect(log).toEqual(['undo b', 'undo a', 'redo a'])
    s.push({ label: 'c', undo: () => {}, redo: () => {} })
    expect(s.future.value).toEqual([])
    expect(s.past.value.map((o) => o.label)).toEqual(['a', 'c'])
  })

  it('keeps a failed operation where it was and reports the error', async () => {
    const s = createUndoStack()
    s.push({ label: 'x', undo: () => Promise.reject(new Error('server said no')), redo: () => {} })
    expect(await s.undo()).toBe(false)
    expect(s.past.value).toHaveLength(1)
    expect(s.future.value).toHaveLength(0)
    expect((s.error.value as Error).message).toBe('server said no')
  })
})

describe('observation edits with undo', () => {
  it('creates, updates, and undoes both against the current revision', async () => {
    const srv = fakeServer()
    const ed = createObservationEditor(srv.api)
    ed.open('area', 'osm')
    await ed.save('way/1', measured(20), null)
    await ed.save('way/1', measured(25), srv.of('way/1'))
    expect(srv.of('way/1')).toMatchObject({ height_m: 25, revision: 2 })
    await ed.stack.undo() // the update: the earlier values come back (a new revision)
    expect(srv.of('way/1')).toMatchObject({ height_m: 20, revision: 3 })
    await ed.stack.undo() // the creation: deleted with the revision the server holds now
    expect(srv.of('way/1')).toBeNull()
    expect(srv.calls.at(-1)).toBe('delete obs-1@3')
    await ed.stack.redo() // created again (a new id)
    await ed.stack.redo() // and updated to 25
    expect(srv.of('way/1')).toMatchObject({ id: 'obs-2', height_m: 25, revision: 2 })
  })

  it('restores a removed observation with its values', async () => {
    const srv = fakeServer()
    const ed = createObservationEditor(srv.api)
    ed.open('area', 'osm')
    const o = await ed.save('way/2', { ...measured(0), method_class: 'storey_count', height_m: null, storeys: 7 }, null)
    await ed.remove('way/2', o)
    expect(srv.of('way/2')).toBeNull()
    await ed.stack.undo()
    expect(srv.of('way/2')).toMatchObject({ method_class: 'storey_count', storeys: 7, height_m: null })
    await ed.stack.redo()
    expect(srv.of('way/2')).toBeNull()
  })

  it('stays put when the observation was changed elsewhere (409) and follows a refreshed list', async () => {
    const srv = fakeServer()
    const ed = createObservationEditor(srv.api)
    ed.open('area', 'osm')
    await ed.save('way/3', measured(10), null)
    const row = srv.of('way/3')!
    srv.rows.set(row.id, { ...row, height_m: 12, revision: 5 }) // another tab changed it
    expect(await ed.stack.undo()).toBe(false)
    expect(ed.stack.past.value).toHaveLength(1)
    ed.sync([...srv.rows.values()]) // the list refetched after the event
    expect(await ed.stack.undo()).toBe(true)
    expect(srv.of('way/3')).toBeNull()
  })

  it('starts a new history for another area', async () => {
    const srv = fakeServer()
    const ed = createObservationEditor(srv.api)
    ed.open('a', 'osm')
    await ed.save('way/1', measured(10), null)
    ed.open('b', 'osm')
    expect(ed.stack.past.value).toHaveLength(0)
  })
})

describe('dataset events', () => {
  const e = (type: string, payload: Record<string, unknown> = {}) => ({ topic: 'dataset', type, payload })
  it('refresh the study areas, and only one area’s observation lists for an observation', () => {
    expect(keysFor(e('dataset.build.completed', { area: 'x' }))).toEqual([['api', 'v1', 'study-areas']])
    expect(keysFor(e('dataset.imported', { area: 'x' }))).toEqual([['api', 'v1', 'study-areas'], ['api', 'v1', 'projects']])
    expect(keysFor(e('dataset.observation.updated', { area: 'x' }))).toEqual([
      ['api', 'v1', 'study-areas', 'x', 'observations'],
      ['api', 'v1', 'study-areas', 'x', 'worklist'],
    ])
  })
})
