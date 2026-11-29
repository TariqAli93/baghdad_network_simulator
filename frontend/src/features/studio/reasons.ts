/**
 * Why a Studio action is unavailable, as the prerequisite the user can act on (shown by ExplainedAction or as a menu
 * item's subtitle). Each function returns null when the action is available. Pure: tests/unit/studio-reasons.spec.ts.
 * The conditions are the ones the Studio already enforced; only their explanation is new.
 */
type T = (key: string, values?: Record<string, unknown>) => string

export interface DesignState {
  /** an experiment is open (its working copy) */
  open: boolean
  /** the open experiment exists as a saved file (not only a recovered draft of a deleted one) */
  saved: boolean
  selectedCarriers: number
  enabledStations: number
  errors: number
  /** the carrier shown on the map */
  carrier: string | null
}

/** Simulate (toolbar, Ctrl+Enter): a saved run needs carriers, an enabled station and a configuration without errors */
export function simulateReason(s: DesignState, t: T): string | null {
  if (!s.open) return t('studio.reasons.noExperiment')
  if (!s.selectedCarriers) return t('studio.reasons.noCarrier')
  if (!s.enabledStations) return t('studio.reasons.noStation')
  if (s.errors) return t('studio.run.blocked')
  return null
}

/** Save and Save as: the core refuses a configuration with errors */
export function saveReason(s: Pick<DesignState, 'open' | 'errors'>, t: T): string | null {
  if (!s.open) return t('studio.reasons.noExperiment')
  if (s.errors) return t('studio.lifecycle.blocked')
  return null
}

/** Rename, Duplicate, Duplicate as candidate 6G, Delete act on the saved file */
export function savedOnlyReason(s: Pick<DesignState, 'open' | 'saved'>, t: T): string | null {
  if (!s.open) return t('studio.reasons.noExperiment')
  if (!s.saved) return t('studio.reasons.notSaved')
  return null
}

/** the printable report of the newest run of this experiment */
export function reportReason(newestRun: string | null, t: T): string | null {
  return newestRun ? null : t('studio.lifecycle.noRunYet')
}

/** station import (A4) previews against the saved experiment's id */
export function importReason(s: Pick<DesignState, 'open' | 'saved'>, t: T): string | null {
  return savedOnlyReason(s, t)
}

/** the hexagonal distribution and automatic planning work on one carrier of the open design */
export function carrierToolReason(s: Pick<DesignState, 'open' | 'carrier'>, t: T): string | null {
  if (!s.open) return t('studio.reasons.noExperiment')
  if (!s.carrier) return t('studio.reasons.noShownCarrier')
  return null
}

/** place on the first N roofs of the site rule: the rule's roofs come with the design's validation */
export function ruleRoofsReason(roofs: number | null, t: T): string | null {
  if (roofs === null) return t('studio.reasons.checking')
  if (roofs === 0) return t('studio.reasons.noRuleRoof')
  return null
}

/** open a saved run as a new experiment: a run chosen above, which the core can rebuild exactly */
export function reopenReason(pick: string | null, refused: string | null, t: T): string | null {
  if (!pick) return t('studio.reasons.pickRun')
  return refused
}

/** the saved-run view of the results drawer */
export function runViewReason(runs: number, t: T): string | null {
  return runs ? null : t('studio.lifecycle.noRunYet')
}
