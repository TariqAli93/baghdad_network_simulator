/**
 * The Projects screen's project register: a project is a study area with its data.
 *
 * - New project: the Study Area screen's new-area form (POST /api/v1/study-areas through the core's proposal, then
 *   an OpenStreetMap snapshot and a scene build there).
 * - New project with this boundary: the same form filled with the selected area's centre, receiver size and building
 *   margin; created unchanged, the area records that it was copied from that one (checked by the server). Only the
 *   boundary is copied: the OSM snapshot, scenes, observations, experiments and runs belong to their own study area
 *   and are not duplicated (runs are immutable records of the area they were made for).
 * - Import and export: the .bnsproj archive (features/data/archive.ts; A3).
 *
 * Nothing here computes or writes: it prepares the existing screens' forms. The pure helpers are unit-tested.
 */
import { useRouter } from 'vue-router'

import type { StudyAreaOut } from '@/api/generated/model'
import { useStudyAreaStore } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

/** the backend's name rule for study areas (bns_studio.services.areas.NAME) */
export const AREA_NAME = /^[a-z][a-z0-9_]{2,47}$/

/** a free name for the copy of an area: "<name>_copy", "<name>_copy2", … within the 48-character rule */
export function copyName(name: string, taken: readonly string[]): string {
  const used = new Set(taken)
  for (let i = 1; i < 1000; i++) {
    const suffix = i === 1 ? '_copy' : `_copy${i}`
    const candidate = name.slice(0, 48 - suffix.length) + suffix
    if (AREA_NAME.test(candidate) && !used.has(candidate)) return candidate
  }
  return ''
}

export interface Boundary {
  lat: number
  lon: number
  width_m: number
  height_m: number
  margin_m: number
}

/** the core's rectangle of a configured area: centre, receiver width (east-west) and height (north-south), margin */
export function boundaryOf(a: Pick<StudyAreaOut, 'center_lat' | 'center_lon' | 'receiver_area_m' | 'margin_m'>): Boundary {
  return { lat: a.center_lat, lon: a.center_lon, width_m: a.receiver_area_m[0]!, height_m: a.receiver_area_m[1]!, margin_m: a.margin_m }
}

export function useProjectActions() {
  const router = useRouter()
  const ui = useUiStore()
  const area = useStudyAreaStore()

  function openForm(): void {
    area.tab = 'draw'
    ui.panel('study-area', 'left').collapsed = false
    area.createPending = true
    void router.push('/study-area')
  }

  /** the Study Area's new-area form, empty (centre and size typed in, or an outline drawn on the map) */
  function newProject(): void {
    area.copySource = null
    area.createFrom = 'numeric'
    area.newName = ''
    area.newDescription = ''
    openForm()
  }

  /** the new-area form with this area's boundary and a free name; the user names it and creates it there */
  function sameBoundary(source: StudyAreaOut, taken: readonly string[]): void {
    const b = boundaryOf(source)
    area.createFrom = 'numeric'
    area.numeric = { lat: b.lat, lon: b.lon, width_m: b.width_m, height_m: b.height_m }
    area.margin = b.margin_m
    area.newName = copyName(source.name, taken)
    area.newDescription = ''
    area.copySource = { name: source.name, ...b }
    openForm()
  }

  return { newProject, sameBoundary }
}
