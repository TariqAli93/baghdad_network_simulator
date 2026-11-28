/**
 * The open area's observations and worklist (Vue Query, refreshed by the event stream's `dataset` topic), kept in
 * step with the observation editor so undo and redo act on the revisions the server holds.
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, watch } from 'vue'

import { areaApi, keys, type Observation } from '@/features/study-area/api'
import { useStudyAreaData } from '@/features/study-area/data'
import { useObservationStore } from '@/features/study-area/observations'

export function useAreaObservations() {
  const d = useStudyAreaData()
  const editor = useObservationStore()
  const qc = useQueryClient()
  const enabled = computed(() => !!d.areaName.value)
  const observations = useQuery({ queryKey: computed(() => keys.observations(d.areaName.value)), queryFn: ({ signal }) => areaApi.observations(d.areaName.value, signal), enabled })
  const worklist = useQuery({ queryKey: computed(() => keys.worklist(d.areaName.value)), queryFn: ({ signal }) => areaApi.worklist(d.areaName.value, signal), enabled, staleTime: 30_000 })

  watch(
    [d.areaName, d.variant],
    ([a, v]) => {
      if (a && v) editor.open(a, v)
    },
    { immediate: true },
  )
  watch(
    () => observations.data.value,
    (list) => list && editor.sync(list),
    { immediate: true },
  )
  editor.onChange(() => {
    const a = d.areaName.value
    if (!a) return
    void qc.invalidateQueries({ queryKey: keys.observations(a) })
    void qc.invalidateQueries({ queryKey: keys.worklist(a) })
  })

  const byBuilding = computed(() => new Map<string, Observation>((observations.data.value ?? []).map((o) => [o.building_id, o])))
  return { observations, worklist, byBuilding, editor }
}
