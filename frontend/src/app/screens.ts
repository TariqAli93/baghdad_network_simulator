/** The seven screens, in workflow order (spec v2.1 §2). Settings is a dialog, not a screen. */
import {
  ChartNoAxesCombined,
  FileOutput,
  FolderKanban,
  MapPinned,
  Network,
  RadioTower,
  Route,
} from '@lucide/vue'
import type { Component } from 'vue'

export interface Screen {
  key: 'projects' | 'studyArea' | 'studio' | 'planning' | 'analysis' | 'roadmap' | 'reports'
  path: string
  icon: Component
  /** keyboard shortcut Alt+<n> */
  n: number
}

export const SCREENS: Screen[] = [
  { key: 'projects', path: '/projects', icon: FolderKanban, n: 1 },
  { key: 'studyArea', path: '/study-area', icon: MapPinned, n: 2 },
  { key: 'studio', path: '/studio', icon: RadioTower, n: 3 },
  { key: 'planning', path: '/planning', icon: Network, n: 4 },
  { key: 'analysis', path: '/analysis', icon: ChartNoAxesCombined, n: 5 },
  { key: 'roadmap', path: '/roadmap', icon: Route, n: 6 },
  { key: 'reports', path: '/reports', icon: FileOutput, n: 7 },
]
