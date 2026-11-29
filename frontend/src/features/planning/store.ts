/** Network Planning client state: the plan run and band shown, the planning grid layer and map display, the bottom
 * drawer's tab, the re-evaluation shown on the map and the line-of-sight profile's point. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

export type PlanLayer = 'none' | 'covered' | 'uncovered' | 'sinr_db' | 'serving_site'
export type DrawerTab = 'curve' | 'history' | 'frequency' | 'reevaluate' | 'genetic' | 'profile'

export const usePlanningStore = defineStore('planning', () => {
  const planRunId = ref<string | null>(null)
  const band = ref<string | null>(null)
  const layer = ref<PlanLayer>('covered')
  const showCandidates = ref(true)
  const view3d = ref(false)
  const selectedSite = ref<string | null>(null)
  const drawerTab = ref<DrawerTab>('curve')
  const reevaluationId = ref<string | null>(null)
  const showReevaluation = ref(false)
  const reevaluationSites = ref<string[]>([])
  /** the run re-evaluated when it is not the plan shown (a script multi-site run), and its carrier */
  const reevalRunId = ref<string | null>(null)
  const reevalCarrier = ref<string | null>(null)
  /** the receiver point of the line-of-sight profile: the last point inspected on the map */
  const profilePoint = ref<{ lon: number; lat: number } | null>(null)
  return { planRunId, band, layer, showCandidates, view3d, selectedSite, drawerTab, reevaluationId, showReevaluation, reevaluationSites, reevalRunId, reevalCarrier, profilePoint }
})
