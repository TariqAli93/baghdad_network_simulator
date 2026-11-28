/**
 * Server data of the Network Planning screen (shared by its panels through the Vue Query cache): the recorded
 * site plans of the active project, the chosen plan and band, its run detail (grid layers) and classification.
 */
import { computed } from 'vue'

import { useListSitePlans } from '@/api/generated/analysis/analysis'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useGetRun, useListRuns } from '@/api/generated/runs/runs'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { defaultArea, sortRows } from '@/features/projects/util'
import { candidateRoofs, planCriterion, selectedSites } from '@/features/planning/plan'
import { usePlanningStore } from '@/features/planning/store'
import { useUiStore } from '@/stores/ui'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

export function usePlanningData() {
  const ui = useUiStore()
  const store = usePlanningStore()

  const plans = useListSitePlans({ query: { staleTime: 60_000 } })
  const areas = useListStudyAreas({ query: { staleTime: 5 * 60_000 } })
  const area = computed(() => defaultArea(areas.data.value ?? [], ui.activeProject))
  const areaPlans = computed(() => sortRows((plans.data.value?.plans ?? []).filter((p) => p.area === area.value?.name), (p) => p.created_utc, 'desc'))
  const otherPlans = computed(() => (plans.data.value?.plans.length ?? 0) - areaPlans.value.length)
  /** other projects that have recorded plans, with their count */
  const otherAreas = computed(() => {
    const out = new Map<string, number>()
    for (const p of plans.data.value?.plans ?? []) if (p.area && p.area !== area.value?.name) out.set(p.area, (out.get(p.area) ?? 0) + 1)
    return [...out].map(([name, n]) => ({ name, n }))
  })
  const plan = computed(() => areaPlans.value.find((p) => p.run_id === store.planRunId) ?? areaPlans.value[0] ?? null)
  const band = computed(() => plan.value?.bands.find((b) => b.scenario_id === store.band) ?? plan.value?.bands[0] ?? null)
  const roofs = computed(() => candidateRoofs(plan.value?.candidate_roofs))
  const sites = computed(() => (band.value ? selectedSites(band.value, roofs.value) : []))
  const criterion = computed(() => (plan.value ? planCriterion(plan.value, plans.data.value?.rows ?? []) : null))

  const runs = useListRuns({ query: { staleTime: 15_000 } })
  const classification = computed(() => new Map((runs.data.value ?? []).map((r) => [r.run_id, r.classification])))
  const runId = computed(() => plan.value?.run_id ?? '')
  const run = useGetRun(runId, { query: { enabled: computed(() => !!runId.value), ...FOREVER } })
  const runCarrier = computed(() => run.data.value?.carriers.find((c) => c.id === band.value?.scenario_id) ?? null)
  const presentation = useGetPresentation({ query: FOREVER })
  const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)

  return { plans, areas, area, areaPlans, otherPlans, otherAreas, plan, band, roofs, sites, criterion, runs, classification, runId, run, runCarrier, presentation, colors }
}
