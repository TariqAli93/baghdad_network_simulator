/**
 * Selections of the Analysis screen (client state only; the runs themselves live in Vue Query's cache). Kept in a
 * store so a screen evicted from the keep-alive cache comes back with the same runs, carriers and layer.
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'

import type { RunMetric } from '@/features/analysis/compare'

export type AnalysisTab = 'comparison' | 'validation'
/** single: carriers of one run; runs: across runs; ab: two runs' maps and their difference; recorded: recorded analyses */
export type ComparisonMode = 'single' | 'runs' | 'ab' | 'recorded'

export const useAnalysisStore = defineStore('analysis', () => {
  const tab = ref<AnalysisTab>('comparison')
  const mode = ref<ComparisonMode>('single')
  const runId = ref<string | null>(null)
  const runA = ref<string | null>(null)
  const runB = ref<string | null>(null)
  const runIds = ref<string[]>([])
  const metric = ref<RunMetric>('coverage')
  const carrierA = ref<string | null>(null)
  const carrierB = ref<string | null>(null)
  const layer = ref<string>('sinr_db')
  const trFolder = ref<string | null>(null)
  const trModel = ref<string | null>(null)
  const trBand = ref<string | null>(null)
  const sensLoad = ref<number | null>(null)
  return { tab, mode, runId, runA, runB, runIds, metric, carrierA, carrierB, layer, trFolder, trModel, trBand, sensLoad }
})
