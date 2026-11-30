import { describe, expect, it } from 'vitest'

import type { MigrationListItem, MigrationReport, ProjectSummary, StudyAreaOut } from '@/api/generated/model'
import { defaultRow, entityOutcomes, migrationTotals, rowsFromAreas, rowsFromProjects } from '@/features/projects/util'

const project = (id: string, area: string, role: string, lastActivity: string | null): ProjectSummary =>
  ({
    id,
    name: area,
    legacy_area: area,
    study_areas: [{ id: `sa-${id}`, name: area, role, approved: role === 'study district', area_m2: 1e6 }],
    counts: { experiments: 3, deleted_experiments: 1, runs: 7, invalid_runs: 2, scene_builds: 4, buildings: 10000 },
    last_activity: lastActivity,
    status: 'results',
  }) as unknown as ProjectSummary

describe('project rows', () => {
  it('come from the database with its counts, keyed by the study area name', () => {
    const [row] = rowsFromProjects([project('p1', 'study', 'study district', '2026-11-27T20:55:25+00:00')])
    expect(row).toEqual({
      key: 'p1', name: 'study', role: 'study district', approved: true, km2: 1, experiments: 3, runs: 7,
      invalidRuns: 2, variants: 4, lastActivity: '2026-11-27T20:55:25+00:00', projectId: 'p1', status: 'results', areas: 1,
    })
  })

  it('fall back to the configured study areas before any import', () => {
    const areas = [{ name: 'dev', role: 'development fixture', approved: false, receiver_area_m: [1000, 500], variants: ['osm'] }] as unknown as StudyAreaOut[]
    const [row] = rowsFromAreas(areas, new Map([['dev', { experiments: 1, runs: 2, invalidRuns: 0 }]]))
    expect(row).toMatchObject({ key: 'dev', km2: 0.5, experiments: 1, runs: 2, variants: 1, projectId: null })
  })

  it('show the open project only: never a default one (Task 04)', () => {
    const rows = rowsFromProjects([project('a', 'dev', 'development fixture', null), project('b', 'study', 'study district', null)])
    expect(defaultRow(rows, 'a')?.key).toBe('a')
    expect(defaultRow(rows, null)).toBeNull()
    expect(defaultRow(rows, 'gone')).toBeNull()
    expect(defaultRow([], null)).toBeNull()
  })
})

describe('legacy import report', () => {
  it('sums entity counts and counts the listed issues', () => {
    const report = {
      imported: { run: 2, building: 10 }, updated: { experiment: 1 }, skipped: { run: 30 },
      conflicts: [{ path: 'a', entity: 'run', message: 'm' }], unsupported: [], errors: [],
      missing_artifacts: [{ path: 'x', what: 'manifest.json', files_present: [] }], warnings: ['w1', 'w2'],
    } as unknown as MigrationReport
    expect(migrationTotals(report)).toEqual({ imported: 12, updated: 1, skipped: 30, conflicts: 1, unsupported: 0, errors: 0, missing: 1, warnings: 2 })
    expect(entityOutcomes(report)).toEqual([
      { entity: 'building', imported: 10, updated: 0, skipped: 0 },
      { entity: 'experiment', imported: 0, updated: 1, skipped: 0 },
      { entity: 'run', imported: 2, updated: 0, skipped: 30 },
    ])
  })

  it('reads the list item counts as they are', () => {
    const item = { imported: 5, updated: 0, skipped: 9, conflicts: 0, unsupported: 1, errors: 0, missing_artifacts: 7, warnings: 3 } as MigrationListItem
    expect(migrationTotals(item)).toEqual({ imported: 5, updated: 0, skipped: 9, conflicts: 0, unsupported: 1, errors: 0, missing: 7, warnings: 3 })
  })
})
