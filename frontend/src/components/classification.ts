/**
 * The scientific classification of a result by its exact result code (bns.analysis.classification: VALIDATED_RESULTS,
 * the PENDING row, SENSITIVITY, CUSTOM, SIMULATION_RESULTS, PRELIMINARY). Matched by equality, never by searching the
 * text (issue 13): a text the codes do not name is shown as recorded, in the neutral tone.
 */
export type ClassKind = 'validated' | 'baseline' | 'sensitivity' | 'custom' | 'simulation' | 'preliminary' | 'notRecorded'

export const CLASS_CODES: Readonly<Record<string, ClassKind>> = {
  'Validated Research Results': 'validated',
  'Research Baseline · Validation Pending': 'baseline',
  'Sensitivity Analysis': 'sensitivity',
  'Custom Experiment': 'custom',
  'Simulation Results': 'simulation',
  'Preliminary Simulation': 'preliminary',
}

/** the class of a recorded result code; null or an unknown text is `notRecorded` */
export function classKind(result: string | null | undefined): ClassKind {
  return CLASS_CODES[(result ?? '').trim()] ?? 'notRecorded'
}

/** the colour token a class is drawn in (simulation results and unknown texts share the neutral one) */
export function classTone(kind: ClassKind): 'validated' | 'baseline' | 'sensitivity' | 'custom' | 'preliminary' {
  return kind === 'simulation' || kind === 'notRecorded' ? 'preliminary' : kind
}
