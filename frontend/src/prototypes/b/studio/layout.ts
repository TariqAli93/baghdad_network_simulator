/**
 * Atlas's workspace state: the current stage, which sheets are open and how large they are, whether the station card
 * is pinned and the legend folded. Kept in this browser (localStorage, guarded: blocked storage only means the
 * defaults come back); direction-local until a direction is approved. The legend and the stage sheet start folded on
 * small windows (issue 6): the map keeps its largest usable area.
 *
 * The stages and their states (done / stale / not started; the one being worked on is the current stage) are derived
 * from the studio's own state: the backend's validation, its trace status and the result-freshness logic of
 * features/studio/design.ts. Nothing is invented: a stage is stale exactly when design.kind() says so.
 */
import { reactive, watch } from 'vue'

import type { ResultKind } from '@/features/studio/design'

import { atlasSheets } from '../tokens'

export type StageId = 'area' | 'stations' | 'carriers' | 'simulate' | 'results'
export const STAGES: StageId[] = ['area', 'stations', 'carriers', 'simulate', 'results']
export type StageState = 'done' | 'stale' | 'todo' | 'running'

export interface AtlasLayout {
  stage: StageId
  stageOpen: boolean
  stageWidth: number
  resultsOpen: boolean
  resultsHeight: number
  legendOpen: boolean
  cardPinned: boolean
  resultsView: 'carriers' | 'cdf' | 'generations' | 'notes' | 'log'
}

const KEY = 'bns-proto-b.layout.v1'

function small(): boolean {
  return typeof window !== 'undefined' && (window.innerWidth < 1500 || window.innerHeight < 860)
}

export function defaults(): AtlasLayout {
  return {
    stage: 'stations',
    stageOpen: true,
    stageWidth: atlasSheets.stage.default,
    resultsOpen: true,
    resultsHeight: small() ? 232 : atlasSheets.results.default,
    legendOpen: !small(),
    cardPinned: false,
    resultsView: 'carriers',
  }
}

function load(): AtlasLayout {
  const d = defaults()
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<AtlasLayout>
    return { ...d, ...raw, stage: STAGES.includes(raw.stage as StageId) ? (raw.stage as StageId) : d.stage }
  } catch {
    return d
  }
}

let shared: AtlasLayout | null = null

/** the one layout state of the visit (the page and its sheets share it) */
export function useAtlasLayout(): AtlasLayout {
  shared ??= reactive(load())
  return shared
}

/** keep the layout in this browser while the calling component lives (the studio page calls it once) */
export function persistAtlasLayout(): void {
  const state = useAtlasLayout()
  watch(
    state,
    () => {
      try {
        localStorage.setItem(KEY, JSON.stringify(state))
      } catch {
        /* storage blocked: the layout lasts for this visit */
      }
    },
    { deep: true },
  )
}

export interface StageInput {
  hasExperiment: boolean
  datasetChecked: boolean
  areaErrors: number
  enabledStations: number
  stationErrors: number
  selectedCarriers: number
  transmittingCarriers: number
  carrierErrors: number
  /** design.kind(job): the result-freshness state of the shown carrier */
  kind: ResultKind
  /** traces still missing for every selected carrier (null: not known yet) */
  missing: number | null
  /** the propagation jobs a run of the design needs (0: nothing to simulate) */
  jobs: number | null
  viewingRun: boolean
}

/** each stage's state, from the studio's own state (pure: unit-testable) */
export function stageStates(i: StageInput): Record<StageId, StageState> {
  const area: StageState = i.hasExperiment && i.datasetChecked && !i.areaErrors ? 'done' : 'todo'
  const stations: StageState = i.enabledStations > 0 && !i.stationErrors ? 'done' : 'todo'
  const carriers: StageState = i.selectedCarriers > 0 && i.transmittingCarriers > 0 && !i.carrierErrors ? 'done' : 'todo'
  const simulate: StageState = i.kind === 'running' ? 'running' : i.missing === 0 && (i.jobs ?? 0) > 0 && i.enabledStations > 0 ? 'done' : i.kind === 'stale' ? 'stale' : 'todo'
  const results: StageState = i.viewingRun || i.kind === 'current' ? 'done' : i.kind === 'stale' ? 'stale' : 'todo'
  return { area, stations, carriers, simulate, results }
}
