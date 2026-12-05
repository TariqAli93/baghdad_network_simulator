/**
 * The Studio's workflow (Atlas, docs/web-studio/design-system.md; phase7-direction-b.md §2.2): the five stages
 * Area → Stations → Carriers → Simulate → Results, each done / stale / running / not started, derived from the studio's
 * own state (the backend's validation, its trace status and the result-freshness rule of design.ts). Nothing is
 * invented here: a stage is stale exactly when design.kind() says so. Pure functions, tests/unit/studio-stages.spec.ts.
 *
 * Also the workspace's layout (which stage is open, sheet sizes and fold states, the pinned card, the results view),
 * kept in this browser (localStorage, guarded: blocked storage only means the defaults come back). On small windows
 * (below 1500 × 860) the results sheet starts lower and the legend folded, so the map keeps its largest usable area.
 */
import { reactive, watch } from 'vue'

import type { IssueOut } from '@/api/generated/model'
import type { ResultKind } from '@/features/studio/design'
import { sheets } from '@/styles/tokens'

export type StageId = 'area' | 'stations' | 'carriers' | 'simulate' | 'results'
export const STAGES: readonly StageId[] = ['area', 'stations', 'carriers', 'simulate', 'results']
export type StageState = 'done' | 'stale' | 'todo' | 'running'

export interface StageInput {
  hasExperiment: boolean
  /** the backend checked the experiment's dataset (validation.dataset) */
  datasetChecked: boolean
  areaErrors: number
  enabledStations: number
  stationErrors: number
  selectedCarriers: number
  /** selected carriers on which at least one station transmits (the core's rule, from the validation) */
  transmittingCarriers: number
  carrierErrors: number
  /** design.kind(job): the result-freshness state of the shown carrier */
  kind: ResultKind
  /** traces still missing for every selected carrier (null: not known yet) */
  missing: number | null
  /** the propagation jobs a run of the design needs (null: not known yet) */
  jobs: number | null
  /** a saved run is shown (the results stage is then about that run) */
  viewingRun: boolean
}

/** each stage's state, from the studio's own state */
export function stageStates(i: StageInput): Record<StageId, StageState> {
  const area: StageState = i.hasExperiment && i.datasetChecked && !i.areaErrors ? 'done' : 'todo'
  const stations: StageState = i.hasExperiment && i.enabledStations > 0 && !i.stationErrors ? 'done' : 'todo'
  const carriers: StageState = i.hasExperiment && i.selectedCarriers > 0 && i.transmittingCarriers > 0 && !i.carrierErrors ? 'done' : 'todo'
  const simulate: StageState =
    i.kind === 'running' ? 'running' : i.missing === 0 && (i.jobs ?? 0) > 0 && i.enabledStations > 0 ? 'done' : i.kind === 'stale' ? 'stale' : 'todo'
  const results: StageState = i.viewingRun || i.kind === 'current' ? 'done' : i.kind === 'stale' ? 'stale' : 'todo'
  return { area, stations, carriers, simulate, results }
}

export interface GuideInput extends StageInput {
  /** selected carriers on which no station transmits (they are left out of a run) */
  silentCarriers: string[]
  /** validation errors that belong to no area, station or carrier (stageIssues' simulate count) */
  otherErrors: number
}

/** what the user should do next: the stage to act in and why (a key under studio.guide), in the stages' order */
export interface Guide {
  stage: StageId
  key: 'checking' | 'area' | 'noStation' | 'stationErrors' | 'noCarrier' | 'noTransmitter' | 'carrierErrors' | 'otherErrors' | 'running' | 'silent' | 'simulate' | 'results' | 'complete'
  /** missing: a required step is not done; warn: a run is possible but leaves something out; next: the next action */
  tone: 'missing' | 'warn' | 'next' | 'done'
  values: Record<string, unknown>
}

/** the first thing missing or the next action (null without an experiment: the page offers to open one) */
export function nextStep(i: GuideInput, s: Record<StageId, StageState> = stageStates(i)): Guide | null {
  const g = (stage: StageId, key: Guide['key'], tone: Guide['tone'], values: Record<string, unknown> = {}): Guide => ({ stage, key, tone, values })
  if (!i.hasExperiment) return null
  if (!i.datasetChecked) return g('area', 'checking', 'next')
  if (i.areaErrors) return g('area', 'area', 'missing', { n: i.areaErrors })
  if (!i.enabledStations) return g('stations', 'noStation', 'missing')
  if (i.stationErrors) return g('stations', 'stationErrors', 'missing', { n: i.stationErrors })
  if (!i.selectedCarriers) return g('carriers', 'noCarrier', 'missing')
  if (!i.transmittingCarriers) return g('stations', 'noTransmitter', 'missing')
  if (i.carrierErrors) return g('carriers', 'carrierErrors', 'missing', { n: i.carrierErrors })
  if (i.otherErrors) return g('simulate', 'otherErrors', 'missing', { n: i.otherErrors })
  if (s.simulate === 'running') return g('simulate', 'running', 'next')
  if (i.silentCarriers.length) return g('stations', 'silent', 'warn', { carriers: i.silentCarriers.join(', '), n: i.silentCarriers.length })
  if (s.simulate !== 'done') return g('simulate', 'simulate', 'next', { n: i.missing ?? '…' })
  if (s.results !== 'done') return g('results', 'results', 'next')
  return g('results', 'complete', 'done')
}

const AREA_CODES = new Set(['area_unknown', 'variant_unknown'])

/** the validation errors that belong to a stage (its rail step shows the count; Save and Simulate stay blocked) */
export function stageIssues(errors: Pick<IssueOut, 'code' | 'station' | 'carrier'>[]): Record<StageId, number> {
  const out: Record<StageId, number> = { area: 0, stations: 0, carriers: 0, simulate: 0, results: 0 }
  for (const e of errors) {
    if (AREA_CODES.has(e.code)) out.area++
    else if (e.station) out.stations++
    else if (e.carrier) out.carriers++
    else out.simulate++
  }
  return out
}

export type ResultsView = 'carriers' | 'cdf' | 'generations' | 'notes' | 'autoplan' | 'profile' | 'log'
export const RESULTS_VIEWS: readonly ResultsView[] = ['carriers', 'cdf', 'generations', 'notes', 'autoplan', 'profile', 'log']

export interface StudioLayout {
  stage: StageId
  stageOpen: boolean
  stageWidth: number
  resultsOpen: boolean
  resultsHeight: number
  legendOpen: boolean
  cardPinned: boolean
  resultsView: ResultsView
}

const KEY = 'bns-studio.layout.v1'

function small(): boolean {
  return typeof window !== 'undefined' && (window.innerWidth < 1500 || window.innerHeight < 860)
}

export function layoutDefaults(isSmall = small()): StudioLayout {
  return {
    stage: 'stations',
    stageOpen: true,
    stageWidth: sheets.stage.default,
    resultsOpen: true,
    resultsHeight: isSmall ? 232 : sheets.results.default,
    legendOpen: !isSmall,
    cardPinned: false,
    resultsView: 'carriers',
  }
}

/** a stored layout, read defensively: unknown or broken values fall back to the defaults */
export function readLayout(raw: unknown, d: StudioLayout = layoutDefaults()): StudioLayout {
  const r = (raw && typeof raw === 'object' ? raw : {}) as Partial<Record<keyof StudioLayout, unknown>>
  const bool = (v: unknown, f: boolean) => (typeof v === 'boolean' ? v : f)
  const size = (v: unknown, f: number, min: number, max: number) => (typeof v === 'number' && Number.isFinite(v) ? Math.min(max, Math.max(min, Math.round(v))) : f)
  return {
    stage: STAGES.includes(r.stage as StageId) ? (r.stage as StageId) : d.stage,
    stageOpen: bool(r.stageOpen, d.stageOpen),
    stageWidth: size(r.stageWidth, d.stageWidth, sheets.stage.min, sheets.stage.max),
    resultsOpen: bool(r.resultsOpen, d.resultsOpen),
    resultsHeight: size(r.resultsHeight, d.resultsHeight, sheets.results.min, sheets.results.max),
    legendOpen: bool(r.legendOpen, d.legendOpen),
    cardPinned: bool(r.cardPinned, d.cardPinned),
    resultsView: RESULTS_VIEWS.includes(r.resultsView as ResultsView) ? (r.resultsView as ResultsView) : d.resultsView,
  }
}

let shared: StudioLayout | null = null

function load(): StudioLayout {
  try {
    return readLayout(JSON.parse(localStorage.getItem(KEY) ?? '{}'))
  } catch {
    return layoutDefaults()
  }
}

/** the one layout state of the visit (the page and its sheets share it) */
export function useStudioLayout(): StudioLayout {
  shared ??= reactive(load())
  return shared
}

/** keep the layout in this browser while the calling component lives (the Studio page calls it once) */
export function persistStudioLayout(): void {
  const state = useStudioLayout()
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

/**
 * Where the sheets sit on the map (px, logical: start = the reading start). The free map is what they leave; its
 * insets go to the map (physical sides: the map is never mirrored), so fitting, the controls and the scale bar keep to
 * it. Pure: unit-tested.
 */
export interface Geometry {
  top: number
  start: number
  end: number
  bottom: number
}

export const GAP = 12
/** the command sheet: the stage rail (52) and the stage's actions (44) with a hairline between them */
export const COMMAND_HEIGHT = 97
export const PILL_ROW = 40
export const CONTROLS_WIDTH = 44

export function sheetGeometry(l: Pick<StudioLayout, 'stageOpen' | 'stageWidth' | 'resultsOpen' | 'resultsHeight'>, pinned: boolean): Geometry {
  const top = GAP + COMMAND_HEIGHT + GAP
  const start = l.stageOpen ? GAP + l.stageWidth + GAP : GAP
  const bottom = l.resultsOpen ? GAP + l.resultsHeight + GAP : GAP + PILL_ROW + GAP
  const end = GAP + (pinned ? sheets.card.width + GAP : 0) + CONTROLS_WIDTH + GAP
  return { top, start, end, bottom }
}

/** the geometry as the map's physical insets */
export function mapInsets(g: Geometry, rtl: boolean): { top: number; bottom: number; left: number; right: number } {
  return { top: g.top, bottom: g.bottom, left: rtl ? g.end : g.start, right: rtl ? g.start : g.end }
}
