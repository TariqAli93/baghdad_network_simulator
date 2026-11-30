/**
 * Task 04: every screen works inside the open project. The scope filters keep other projects' study areas,
 * experiments and runs out, nothing is chosen by default, and a project's saved state is restored only where it
 * still belongs to the project.
 */
import { describe, expect, it } from 'vitest'

import type { ProjectSummary } from '@/api/generated/model'
import { chosenArea, inScope, ofProject, ofScope, scopeNames } from '@/features/projects/scope'
import { restorable, restoredMapView, stateOf } from '@/features/projects/session'
import { defaultArea } from '@/features/projects/util'

const areas = [{ name: 'karrada' }, { name: 'mansour' }, { name: 'tahrir_bab_al_sharqi_study', role: 'study district' }]
const one = { study_areas: [{ name: 'karrada' }] }

describe('project scope', () => {
  it('has no scope without an open project, so every list is empty', () => {
    expect(scopeNames(null)).toBeNull()
    expect(inScope(areas, null)).toEqual([])
    expect(ofScope([{ area: 'karrada' }], null)).toEqual([])
  })

  it('keeps only the open project’s areas, experiments and runs', () => {
    const names = scopeNames(one)
    expect(inScope(areas, names).map((a) => a.name)).toEqual(['karrada'])
    const runs = [{ area: 'karrada', id: 1 }, { area: 'mansour', id: 2 }, { area: null, id: 3 }, { id: 4 }]
    expect(ofScope(runs, names).map((r) => r.id)).toEqual([1])
  })

  it('an empty project scopes everything out', () => {
    const names = scopeNames({ study_areas: [] })
    expect(names?.size).toBe(0)
    expect(inScope(areas, names)).toEqual([])
    expect(ofScope([{ area: 'karrada' }], names)).toEqual([])
  })

  it('never picks a default area: no study district, no first area', () => {
    expect(chosenArea(areas, null)).toBeNull()
    expect(chosenArea(areas, 'gone')).toBeNull()
    expect(chosenArea(areas, 'mansour')?.name).toBe('mansour')
    expect(defaultArea(areas as never, null)).toBeNull()
    expect(defaultArea(areas as never, 'karrada')?.name).toBe('karrada')
  })
})

describe('project session state', () => {
  it('saves only known screens and the chosen names', () => {
    expect(stateOf('studio', 'karrada', 'exp-1')).toEqual({ screen: 'studio', area: 'karrada', experiment: 'exp-1' })
    expect(stateOf('projects', null, null)).toEqual({ screen: null, area: null, experiment: null })
    expect(stateOf(undefined, null, null).screen).toBeNull()
  })

  it('restores the area only while it belongs to the project', () => {
    const project = (state: Record<string, string | null>) => ({ state, study_areas: one.study_areas }) as unknown as ProjectSummary
    expect(restorable(project({ area: 'karrada', screen: 'planning' }))).toEqual({ area: 'karrada', screen: 'planning' })
    expect(restorable(project({ area: 'mansour', screen: 'nowhere' }))).toEqual({ area: null, screen: null })
    expect(restorable(project({}))).toEqual({ area: null, screen: null })
  })
})

describe('experiments of a project (Task 05: duplicates share areas)', () => {
  const names = scopeNames(one)
  const list = [
    { id: 'mine', area: 'karrada', project_id: 'p-copy' },
    { id: 'source', area: 'karrada', project_id: 'p-source' },
    { id: 'unmirrored', area: 'karrada', project_id: null },
    { id: 'elsewhere', area: 'mansour', project_id: null },
  ]

  it('keeps the project’s own experiments and those of its areas not yet mirrored', () => {
    expect(ofProject(list, names, 'p-copy').map((e) => e.id)).toEqual(['mine', 'unmirrored'])
    expect(ofProject(list, names, 'p-source').map((e) => e.id)).toEqual(['source', 'unmirrored'])
  })

  it('shows nothing without an open project', () => {
    expect(ofProject(list, null, 'p-copy')).toEqual([])
    expect(ofProject(list, names, null)).toEqual([])
  })
})



describe('project map camera state', () => {
  it('round-trips the camera through the existing project state', () => {
    const view = { center: [44.4, 33.3] as [number, number], zoom: 16, pitch: 0, bearing: 0 }
    expect(restoredMapView(stateOf('studyArea', null, null, view).view)).toEqual(view)
  })

  it('ignores invalid or legacy camera values', () => {
    for (const raw of ['old-view', 'null', '{}', '{"center":[500,33],"zoom":16,"pitch":0,"bearing":0}', '{"center":[44,33],"zoom":99,"pitch":0,"bearing":0}']) {
      expect(restoredMapView(raw)).toBeUndefined()
    }
  })
})
