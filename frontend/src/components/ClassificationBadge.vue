<script setup lang="ts">
/**
 * The scientific classification of a result, as bns.analysis.classification computed it for that run (never
 * decided here): Preliminary simulation, Custom experiment, Sensitivity analysis, Research baseline · validation
 * pending, Validated research result. The recorded English label is shown on hover; the colour follows the class.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ result?: string | null; label?: string | null; compact?: boolean }>()
const { t } = useI18n()

const kind = computed(() => {
  const r = (props.result ?? '').toLowerCase()
  if (r.includes('validated')) return 'validated'
  if (r.includes('baseline')) return 'baseline'
  if (r.includes('sensitivity')) return 'sensitivity'
  if (r.includes('custom')) return 'custom'
  // results on synthetic (estimated) building heights: "Simulation Results", never validated research results
  if (r.includes('simulation results')) return 'simulation'
  if (r.includes('not recorded')) return 'notRecorded'
  return 'preliminary'
})
const tone = computed(() => (kind.value === 'notRecorded' || kind.value === 'simulation' ? 'preliminary' : kind.value))
</script>

<template>
  <span class="cls tw:inline-flex tw:max-w-full tw:items-center tw:gap-1.5 tw:rounded-sm tw:px-1.5 tw:py-0.5 tw:text-2xs tw:font-medium" :class="`cls--${tone}`" :title="label ?? result ?? ''">
    <span class="cls__dot" aria-hidden="true" />
    <span class="tw:truncate">{{ t(`classification.${kind}`) }}</span>
  </span>
</template>

<style scoped>
.cls {
  color: rgb(var(--cls));
  background: rgba(var(--cls), 0.1);
  border: 1px solid rgba(var(--cls), 0.28);
}
.cls__dot {
  inline-size: 6px;
  block-size: 6px;
  border-radius: 1px;
  background: rgb(var(--cls));
  flex: none;
}
.cls--preliminary {
  --cls: var(--v-theme-class-preliminary);
}
.cls--custom {
  --cls: var(--v-theme-class-custom);
}
.cls--sensitivity {
  --cls: var(--v-theme-class-sensitivity);
}
.cls--baseline {
  --cls: var(--v-theme-class-baseline);
}
.cls--validated {
  --cls: var(--v-theme-class-validated);
}
</style>
