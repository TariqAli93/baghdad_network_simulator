/** Network Planning client state: the plan run and band shown, the planning grid layer and map display, the bottom
 * drawer's tab and the re-evaluation shown on the map. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

export type PlanLayer = 'none' | 'covered' | 'uncovered' | 'sinr_db' | 'serving_site'
export type DrawerTab = 'curve' | 'history' | 'frequency' | 'reevaluate'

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
  return { planRunId, band, layer, showCandidates, view3d, selectedSite, drawerTab, reevaluationId, showReevaluation, reevaluationSites, reevalRunId, reevalCarrier }
})
