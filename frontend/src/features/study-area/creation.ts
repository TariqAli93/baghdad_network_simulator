/**
 * How a study area created in the studio was made, in the interface's language: built from its creation record
 * (GET /study-areas: `creation`), never from the English description written into configs/study_area.yaml (which stays
 * as recorded). An area configured by hand has no creation record: its own description is shown as written.
 */
import type { StudyAreaOut } from '@/api/generated/model'

type T = (key: string, values?: Record<string, unknown>) => string

export interface AreaCreationText {
  /** the translated provenance sentence */
  how: string
  /** what the user wrote when creating it (shown as written), or null */
  note: string | null
}

export function creationText(area: Pick<StudyAreaOut, 'creation'>, t: T): AreaCreationText | null {
  const c = area.creation
  if (!c) return null
  const when = (c.created_utc ?? '').slice(0, 10)
  const how =
    c.method === 'copied'
      ? t('studyArea.creation.copied', { when, area: c.copied_from ?? '' })
      : c.method === 'entered'
        ? t('studyArea.creation.entered', { when })
        : t('studyArea.creation.drawn', { when, shape: t(`studyArea.draw.kinds.${c.kind}`) })
  return { how, note: c.user_description ?? null }
}
