/**
 * Selections of the Analysis screen (client state only; the runs themselves live in Vue Query's cache). Kept in a
 * store so a screen evicted from the keep-alive cache comes back with the same runs, carriers and layer.
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

export type AnalysisTab = 'comparison' | 'validation'
export type ComparisonMode = 'single' | 'ab'

export const useAnalysisStore = defineStore('analysis', () => {
  const tab = ref<AnalysisTab>('comparison')
  const mode = ref<ComparisonMode>('single')
  const runId = ref<string | null>(null)
  const runA = ref<string | null>(null)
  const runB = ref<string | null>(null)
  const carrierA = ref<string | null>(null)
  const carrierB = ref<string | null>(null)
  const layer = ref<string>('sinr_db')
  const trFolder = ref<string | null>(null)
  const trModel = ref<string | null>(null)
  return { tab, mode, runId, runA, runB, carrierA, carrierB, layer, trFolder, trModel }
})
