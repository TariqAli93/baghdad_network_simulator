<script setup lang="ts">
/**
 * The scientific classification of a result as bns.analysis.classification recorded it, matched by its exact result
 * code (never by a substring): Preliminary Simulation, Custom Experiment, Sensitivity Analysis, Research Baseline ·
 * Validation Pending, Validated Research Results, and Simulation Results (complete synthetic heights). Each class has
 * its own glyph as well as its colour, so it is never told by colour alone; an unknown code is shown as recorded, in
 * the neutral tone. The recorded English label is the tooltip.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ result?: string | null; label?: string | null; size?: 'sm' | 'md' }>()
const { t } = useI18n()

type ClassKind = 'preliminary' | 'custom' | 'sensitivity' | 'baseline' | 'validated' | 'simulation' | 'unknown'
const CODES: Record<string, ClassKind> = {
  'Preliminary Simulation': 'preliminary',
  'Custom Experiment': 'custom',
  'Sensitivity Analysis': 'sensitivity',
  'Research Baseline · Validation Pending': 'baseline',
  'Validated Research Results': 'validated',
  'Simulation Results': 'simulation',
}
const kind = computed<ClassKind>(() => CODES[(props.result ?? '').trim()] ?? 'unknown')
const text = computed(() => (kind.value === 'unknown' ? (props.result ?? t('classification.notRecorded')) : t(`classification.${kind.value}`)))
</script>

<template>
  <span class="cb" :class="[`cb--${kind}`, `cb--${size ?? 'md'}`]" :title="label ?? result ?? ''" :data-class="kind">
    <svg class="cb__g" viewBox="0 0 10 10" aria-hidden="true">
      <circle v-if="kind === 'preliminary' || kind === 'unknown'" cx="5" cy="5" r="3.4" fill="none" stroke="currentColor" stroke-width="1.4" />
      <template v-else-if="kind === 'simulation'"><circle cx="5" cy="5" r="3.4" fill="none" stroke="currentColor" stroke-width="1.4" /><path d="M5 1.6 A3.4 3.4 0 0 1 5 8.4 Z" fill="currentColor" /></template>
      <path v-else-if="kind === 'custom'" d="M5 1 L9 5 L5 9 L1 5 Z" fill="currentColor" />
      <path v-else-if="kind === 'sensitivity'" d="M1 7.5 L3.5 3 L6 6 L9 1.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" />
      <rect v-else-if="kind === 'baseline'" x="1.7" y="1.7" width="6.6" height="6.6" fill="none" stroke="currentColor" stroke-width="1.4" />
      <template v-else><rect x="1" y="1" width="8" height="8" fill="currentColor" /><path d="M2.8 5.1 L4.4 6.6 L7.3 3.4" fill="none" stroke="rgb(var(--v-theme-surface))" stroke-width="1.4" /></template>
    </svg>
    <span class="cb__t">{{ text }}</span>
  </span>
</template>

<style scoped>
.cb {
  --c: var(--v-theme-class-preliminary);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-inline-size: 100%;
  block-size: 20px;
  padding-inline: 6px 7px;
  border: 1px solid color-mix(in srgb, rgb(var(--c)) 50%, transparent);
  border-inline-start: 3px solid rgb(var(--c));
  border-radius: 2px;
  background: color-mix(in srgb, rgb(var(--c)) 8%, transparent);
  color: rgb(var(--c));
  font-size: var(--ia-fs-caption);
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}
.cb--sm {
  block-size: 18px;
  gap: 5px;
}
.cb__g {
  inline-size: 10px;
  block-size: 10px;
  flex: none;
}
.cb__t {
  overflow: hidden;
  text-overflow: ellipsis;
}
.cb--custom {
  --c: var(--v-theme-class-custom);
}
.cb--sensitivity {
  --c: var(--v-theme-class-sensitivity);
}
.cb--baseline {
  --c: var(--v-theme-class-baseline);
}
.cb--validated {
  --c: var(--v-theme-class-validated);
}
</style>
