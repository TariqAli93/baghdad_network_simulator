/** Network Planning client state: the plan run and band shown, the planning grid layer and map display. */
import { defineStore } from 'pinia'
import { ref } from 'vue'

export type PlanLayer = 'none' | 'covered' | 'sinr_db' | 'serving_site'

export const usePlanningStore = defineStore('planning', () => {
  const planRunId = ref<string | null>(null)
  const band = ref<string | null>(null)
  const layer = ref<PlanLayer>('covered')
  const showCandidates = ref(true)
  const view3d = ref(false)
  const selectedSite = ref<string | null>(null)
  return { planRunId, band, layer, showCandidates, view3d, selectedSite }
})
