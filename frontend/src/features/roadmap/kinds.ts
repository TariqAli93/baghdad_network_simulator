/** The glyph of each kind of roadmap item (the kind is always named in text beside it, never by glyph or colour alone). */
import { BadgeCheck, CircleHelp, FlaskConical } from '@lucide/vue'

import type { RoadmapItemKind } from '@/api/generated/model'

export const KIND_ICON: Record<RoadmapItemKind, typeof BadgeCheck> = { verified: BadgeCheck, result: FlaskConical, question: CircleHelp }
