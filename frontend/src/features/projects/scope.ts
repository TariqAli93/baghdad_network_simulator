/**
 * The open project's scope (project-driven Task 04). Every screen reads its study areas, experiments and runs through
 * these wrappers, so it shows only what belongs to the project the user opened (ui.projectId): the project's study
 * areas (database rows), and the experiments and runs of those areas. Without an open project every list is empty;
 * nothing is chosen for the user (no "study district" or first-area fallback).
 */
import { computed, type ComputedRef } from 'vue'

import { useListExperiments } from '@/api/generated/experiments/experiments'
import { useGetProject } from '@/api/generated/projects/projects'
import { useListRuns } from '@/api/generated/runs/runs'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { useUiStore } from '@/stores/ui'

interface Named {
  name: string
  lifecycle?: string
  display_name?: string | null
}
interface InArea {
  area?: string | null
}

/** the names of the open project's study areas; null while no project is open or it is loading */
export function scopeNames(project: { study_areas: readonly Named[] } | null | undefined, activeOnly = false): Set<string> | null {
  return project ? new Set(project.study_areas.filter((a) => !activeOnly || !a.lifecycle || a.lifecycle === 'active').map((a) => a.name)) : null
}

/** items of an area list that belong to the project (none without a project) */
export function inScope<T extends Named>(list: readonly T[] | undefined, names: Set<string> | null): T[] {
  return names ? (list ?? []).filter((a) => names.has(a.name)) : []
}

/** experiments or runs whose study area belongs to the project (none without a project) */
export function ofScope<T extends InArea>(list: readonly T[] | undefined, names: Set<string> | null): T[] {
  return names ? (list ?? []).filter((x) => !!x.area && names.has(x.area)) : []
}

/** experiments of the project: those the database records in it (project_id), else (not mirrored yet) those of its
 * areas; a duplicated project shares its areas with the source, so ownership decides (Task 05) */
export function ofProject<T extends InArea & { project_id?: string | null }>(list: readonly T[] | undefined, names: Set<string> | null, projectId: string | null): T[] {
  if (!names || !projectId) return []
  return (list ?? []).filter((x) => (x.project_id ? x.project_id === projectId : !!x.area && names.has(x.area)))
}

/** the area the user chose in the project, only while it belongs to it (never a default) */
export function chosenArea<T extends Named>(areas: readonly T[], active: string | null): T | null {
  return active ? (areas.find((a) => a.name === active) ?? null) : null
}

export function useActiveProject() {
  const ui = useUiStore()
  const id = computed(() => ui.projectId ?? '')
  const project = useGetProject(id, { query: { enabled: computed(() => !!ui.projectId), retry: false, staleTime: 15_000 } })
  const names = computed(() => (ui.projectId ? scopeNames(project.data.value) : null))
  const activeNames = computed(() => (ui.projectId ? scopeNames(project.data.value, true) : null))
  return { id, project, names, activeNames }
}

type Scoped<Q, T> = Omit<Q, 'data'> & { data: ComputedRef<T[]> }

export function useProjectAreas(options?: { staleTime?: number }) {
  const { activeNames } = useActiveProject()
  const q = useListStudyAreas({ query: { staleTime: options?.staleTime ?? 5 * 60_000 } })
  return { ...q, data: computed(() => inScope(q.data.value, activeNames.value)) } as Scoped<typeof q, NonNullable<typeof q.data.value>[number]>
}

export function useProjectExperiments() {
  const ui = useUiStore()
  const { names } = useActiveProject()
  const q = useListExperiments()
  return { ...q, data: computed(() => ofProject(q.data.value, names.value, ui.projectId)) } as Scoped<typeof q, NonNullable<typeof q.data.value>[number]>
}

export function useProjectRuns(options?: { staleTime?: number }) {
  const ui = useUiStore()
  const { names } = useActiveProject()
  const q = useListRuns({ query: { staleTime: options?.staleTime ?? 15_000 } })
  return { ...q, data: computed(() => ofProject(q.data.value as (NonNullable<typeof q.data.value>[number] & { project_id?: string | null })[] | undefined, names.value, ui.projectId)) } as Scoped<typeof q, NonNullable<typeof q.data.value>[number]>
}
