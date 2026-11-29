/**
 * Why the Study Area's "Create study area" is unavailable, as the prerequisite the user can act on (ExplainedAction).
 * Null when the area can be created. Pure: tested in tests/unit/projects-reasons.spec.ts.
 */
type T = (key: string, values?: Record<string, unknown>) => string

export function createAreaReason(s: { saving: boolean; checking: boolean; name: string; shape: boolean; proposal: { valid: boolean } | null }, t: T): string | null {
  if (s.saving) return null // the button shows its progress
  if (!s.shape) return t('studyArea.reasons.noShape')
  if (!s.name.trim()) return t('studyArea.reasons.noName')
  if (s.checking || !s.proposal) return t('studyArea.reasons.checking')
  if (!s.proposal.valid) return t('studyArea.reasons.invalid')
  return null
}
