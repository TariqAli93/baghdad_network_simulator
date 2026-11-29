/**
 * `ti`: the interface text of a key, with its Latin and numeric runs (quantities, file paths, identifiers) isolated
 * when the interface language is Arabic (text.ts, isolateRuns), for sentences that embed them. Reports and Roadmap
 * use it.
 */
import { useI18n } from 'vue-i18n'

import { display } from '@/features/roadmap/isolate'

export function useIsolatedText(): (key: string, values?: Record<string, unknown>) => string {
  const { t, locale } = useI18n()
  return (key, values) => display(values ? t(key, values) : t(key), locale.value === 'ar' ? 'ar' : 'en')
}
