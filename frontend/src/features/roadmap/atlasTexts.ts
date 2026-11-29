/**
 * Texts only the Atlas Roadmap shows (Phase 7 gate B: the mapped-rate column beside Shannon), in both languages with
 * the same keys (tests/unit/roadmap-stages.spec.ts). Merged into `roadmap.*` when the Roadmap's own chunk loads, so
 * they never enter the eager start-up payload (docs/web-studio/design-system.md §9), as features/studio/atlasTexts.ts.
 */
import { i18n } from '@/i18n'

import ar from './locales/atlas/ar.json'
import en from './locales/atlas/en.json'

i18n.global.mergeLocaleMessage('ar', { roadmap: ar })
i18n.global.mergeLocaleMessage('en', { roadmap: en })

export const atlasTexts = { ar, en }
