/** One Lucide glyph per stage of the workflow (stage rail, stage sheet, its pill). */
import { Antenna, BarChart3, Map as MapIcon, Play, RadioTower } from '@lucide/vue'
import type { Component } from 'vue'

import type { StageId } from './layout'

export const stageIcons: Record<StageId, Component> = {
  area: MapIcon,
  stations: RadioTower,
  carriers: Antenna,
  simulate: Play,
  results: BarChart3,
}
