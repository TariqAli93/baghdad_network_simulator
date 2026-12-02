/**
 * Network Planning → Simulation Studio. The planning tools that act on an experiment's design live in the Studio
 * (they edit the design as one undoable step): objective-driven planning via the Studio-wide dialog, cached SINR
 * refinement in the results drawer, and the approximate placement (hexagonal
 * distribution from the TR 38.901 link budget snapped to eligible roofs, POST /planning/distribute, U5) in the network
 * panel. This screen opens them there through the studio store's one-shot request; it starts nothing itself.
 */
import { useRouter } from 'vue-router'

import { useStudioStore, type StudioRequest } from '@/features/studio/store'

export function usePlanInStudio(): (what: StudioRequest) => void {
  const router = useRouter()
  const studio = useStudioStore()
  return (what) => {
    studio.request = what
    void router.push('/studio')
  }
}
