/**
 * Server data of the Network Planning screen (shared by its panels through the Vue Query cache): the recorded
 * site plans of the active project, the chosen plan and band, its run detail (grid layers) and classification.
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { applyAutoPlan, useListSitePlans } from '@/api/generated/analysis/analysis'
import type { GridMeta } from '@/api/generated/model'
import { api } from '@/api/http'
import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useGetRun } from '@/api/generated/runs/runs'
import { useActiveProject, useProjectAreas, useProjectRuns } from '@/features/projects/scope'
import { defaultArea, sortRows } from '@/features/projects/util'
import { candidateRoofs, planCriterion, selectedSites } from '@/features/planning/plan'
import { usePlanningStore } from '@/features/planning/store'
import { useUiStore } from '@/stores/ui'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

export function usePlanningData() {
  const ui = useUiStore()
  const store = usePlanningStore()

  const plans = useListSitePlans({ query: { staleTime: 60_000 } })
  const areas = useProjectAreas()
  const { names } = useActiveProject()
  const area = computed(() => defaultArea(areas.data.value ?? [], ui.activeArea))
  const areaPlans = computed(() => sortRows((plans.data.value?.plans ?? []).filter((p) => p.area === area.value?.name), (p) => p.created_utc, 'desc'))
  const otherPlans = computed(() => (plans.data.value?.plans ?? []).filter((p) => !!p.area && !!names.value?.has(p.area)).length - areaPlans.value.length)
  /** other projects that have recorded plans, with their count */
  const otherAreas = computed(() => {
    const out = new Map<string, number>()
    // only the open project's other areas: a plan of another project is never offered here
    for (const p of plans.data.value?.plans ?? []) if (p.area && p.area !== area.value?.name && names.value?.has(p.area)) out.set(p.area, (out.get(p.area) ?? 0) + 1)
    return [...out].map(([name, n]) => ({ name, n }))
  })
  const plan = computed(() => areaPlans.value.find((p) => p.run_id === store.planRunId) ?? areaPlans.value[0] ?? null)
  const band = computed(() => plan.value?.bands.find((b) => b.scenario_id === store.band) ?? plan.value?.bands[0] ?? null)
  const roofs = computed(() => candidateRoofs(plan.value?.candidate_roofs))
  const sites = computed(() => (band.value ? selectedSites(band.value, roofs.value) : []))
  const criterion = computed(() => (plan.value ? planCriterion(plan.value, plans.data.value?.rows ?? []) : null))

  const runs = useProjectRuns()
  const classification = computed(() => new Map((runs.data.value ?? []).map((r) => [r.run_id, r.classification])))
  const runId = computed(() => plan.value?.run_id ?? '')
  const run = useGetRun(runId, { query: { enabled: computed(() => !!runId.value), ...FOREVER } })
  const runCarrier = computed(() => run.data.value?.carriers.find((c) => c.id === band.value?.scenario_id) ?? null)
  const presentation = useGetPresentation({ query: FOREVER })
  const colors = computed(() => (presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)

  return { plans, areas, area, areaPlans, otherPlans, otherAreas, plan, band, roofs, sites, criterion, runs, classification, runId, run, runCarrier, presentation, colors }
}

/**
 * A planning grid: a plan's final map (bns.app.planning.final_layer: the recorded arrays, uncovered as the core
 * defines it) or a re-evaluation from the cache, as metadata plus the Float32 cells (indoor cells NaN).
 */
export type PlanGridSource = { kind: 'final'; run: string; carrier: string; layer: string } | { kind: 'reevaluation'; id: string; layer: string }

export function planGridUrl(s: PlanGridSource): string {
  return s.kind === 'final'
    ? `/api/v1/planning/plans/${encodeURIComponent(s.run)}/final/${encodeURIComponent(s.carrier)}/${encodeURIComponent(s.layer)}`
    : `/api/v1/planning/reevaluations/${encodeURIComponent(s.id)}/grids/${encodeURIComponent(s.layer)}`
}

export function usePlanGrid(source: Ref<PlanGridSource | null>) {
  return useQuery({
    queryKey: ['plan-grid', computed(() => (source.value ? planGridUrl(source.value) : null))],
    enabled: computed(() => !!source.value),
    ...FOREVER,
    retry: false,
    queryFn: async ({ signal }) => {
      const base = planGridUrl(source.value!)
      const [meta, bin] = await Promise.all([api.get<GridMeta>(`${base}/meta`, { masked: true }, signal), api.binary(`${base}?masked=true`, signal)])
      if (bin.data.byteLength !== meta.bytes) throw new Error(`grid size ${bin.data.byteLength} ≠ ${meta.bytes}`)
      return { meta, values: new Float32Array(bin.data) }
    },
  })
}

/**
 * A kept plan applied to the design as it is now (bns.app.planning.apply_plan on the server): only the planned
 * carrier's on/off changes on the patched stations; the returned stations replace the design's stations. 409
 * plan_not_applicable when a patched station no longer exists.
 */
export async function applyKeptPlan(config: Record<string, unknown>, patch: Record<string, Record<string, boolean>>) {
  return applyAutoPlan({ config, patch })
}
