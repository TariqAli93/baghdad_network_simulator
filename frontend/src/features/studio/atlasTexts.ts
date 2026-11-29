/**
 * The texts only the Atlas Studio shows (Phase 7 gate B: the workflow rail, the stage sheets, the station card, the
 * results sheet, the legend), in both languages with the same keys (tests/unit/studio-stages.spec.ts). They are merged
 * into the `studio.*` namespace when the Studio's own chunk loads, so they never enter the eager start-up payload
 * (docs/web-studio/design-system.md §9); the studio's shared texts stay in ./locales/{ar,en}.json.
 */
import { i18n } from '@/i18n'

import ar from './locales/atlas/ar.json'
import en from './locales/atlas/en.json'

i18n.global.mergeLocaleMessage('ar', { studio: ar })
i18n.global.mergeLocaleMessage('en', { studio: en })

export const atlasTexts = { ar, en }
