<script setup lang="ts">
/**
 * The scientific classification of a result in Atlas's visual language (issue 13): matched by the exact result
 * codes of bns.analysis.classification (never by searching the text), each class with its own colour token and its
 * own glyph, so the class reads without colour too. The text is the interface language's (classification.*); the
 * recorded English label is the tooltip. A result the codes do not name is shown as recorded.
 */
import { BadgeCheck, CircleDashed, CircleHelp, Flag, FlaskConical, Layers, SlidersHorizontal } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(defineProps<{ result?: string | null; label?: string | null; size?: 'sm' | 'md' }>(), { result: null, label: null, size: 'md' })
const { t } = useI18n()

/** the exact codes (bns.analysis.classification: VALIDATED_RESULTS, PENDING row, SIMULATION_RESULTS, …) */
type ClassKind = 'validated' | 'baseline' | 'sensitivity' | 'custom' | 'simulation' | 'preliminary' | 'notRecorded'
const CODES: Record<string, ClassKind> = {
  'Validated Research Results': 'validated',
  'Research Baseline · Validation Pending': 'baseline',
  'Sensitivity Analysis': 'sensitivity',
  'Custom Experiment': 'custom',
  'Simulation Results': 'simulation',
  'Preliminary Simulation': 'preliminary',
}
const kind = computed<ClassKind>(() => CODES[props.result ?? ''] ?? 'notRecorded')
const icon = computed(() => ({ validated: BadgeCheck, baseline: Flag, sensitivity: SlidersHorizontal, custom: FlaskConical, simulation: Layers, preliminary: CircleDashed, notRecorded: CircleHelp })[kind.value])
const tone = computed(() => (kind.value === 'simulation' || kind.value === 'notRecorded' ? 'preliminary' : kind.value))
const text = computed(() => (kind.value === 'notRecorded' && props.result ? props.result : t(`classification.${kind.value}`)))
</script>

<template>
  <span class="cb" :class="[`cb--${tone}`, `cb--${size}`]" :title="label ?? result ?? ''" :data-class="kind" data-testid="class-badge">
    <component :is="icon" :size="size === 'sm' ? 13 : 14" :stroke-width="2.2" aria-hidden="true" class="cb__icon" />
    <span class="cb__text">{{ text }}</span>
  </span>
</template>

<style scoped>
.cb {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-inline-size: 100%;
  padding-block: 3px;
  padding-inline: 7px 9px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1.3;
  font-weight: 600;
  color: rgb(var(--cls));
  background: rgba(var(--cls), 0.1);
  box-shadow: inset 0 0 0 1px rgba(var(--cls), 0.32);
  white-space: nowrap;
}
.cb--md {
  font-size: 13px;
  padding-block: 4px;
}
.cb__icon {
  flex: none;
}
.cb__text {
  overflow: hidden;
  text-overflow: ellipsis;
}
.cb--preliminary {
  --cls: var(--v-theme-class-preliminary);
}
.cb--custom {
  --cls: var(--v-theme-class-custom);
}
.cb--sensitivity {
  --cls: var(--v-theme-class-sensitivity);
}
.cb--baseline {
  --cls: var(--v-theme-class-baseline);
}
.cb--validated {
  --cls: var(--v-theme-class-validated);
}
</style>
