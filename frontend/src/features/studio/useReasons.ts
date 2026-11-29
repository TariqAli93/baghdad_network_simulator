/** The Studio's reasons (features/studio/reasons.ts) bound to the open design: one computed text (or null) per action. */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesign, type Design } from '@/features/studio/design'
import { carrierToolReason, importReason, saveReason, savedOnlyReason, simulateReason, type DesignState } from '@/features/studio/reasons'
import { useStudioStore } from '@/features/studio/store'

/** inside the Studio page's components; the page itself passes the design it provides */
export function useStudioReasons(provided?: Design) {
  const { t } = useI18n()
  const studio = useStudioStore()
  const design = provided ?? useDesign()
  const state = computed<DesignState>(() => ({
    open: !!studio.config,
    saved: !!studio.saved,
    selectedCarriers: studio.selectedCarriers.length,
    enabledStations: studio.stations.filter((s) => s.enabled).length,
    errors: design.errors.value.length,
    carrier: studio.carrier,
  }))
  return {
    simulate: computed(() => simulateReason(state.value, t)),
    save: computed(() => saveReason(state.value, t)),
    savedOnly: computed(() => savedOnlyReason(state.value, t)),
    stationImport: computed(() => importReason(state.value, t)),
    carrierTool: computed(() => carrierToolReason(state.value, t)),
  }
}
