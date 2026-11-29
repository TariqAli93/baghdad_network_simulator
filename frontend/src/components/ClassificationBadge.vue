<script setup lang="ts">
/**
 * The scientific classification of a result, as bns.analysis.classification computed it for that run (never decided
 * here). Matched by the exact result codes (classification.ts); each class has its own colour token and its own
 * glyph, so the class reads without colour too. The text is the interface language's (classification.*); a result
 * the codes do not name is shown as recorded. The recorded English label is the tooltip. Text on its tint ≥ 5.28:1 in
 * both themes (tests/unit/design-tokens.spec.ts).
 */
import { BadgeCheck, CircleDashed, CircleHelp, Flag, FlaskConical, Layers, SlidersHorizontal } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { classKind, classTone } from './classification'

const props = withDefaults(defineProps<{ result?: string | null; label?: string | null; compact?: boolean }>(), { result: null, label: null, compact: false })
const { t } = useI18n()

const kind = computed(() => classKind(props.result))
const icon = computed(() => ({ validated: BadgeCheck, baseline: Flag, sensitivity: SlidersHorizontal, custom: FlaskConical, simulation: Layers, preliminary: CircleDashed, notRecorded: CircleHelp })[kind.value])
const tone = computed(() => classTone(kind.value))
const text = computed(() => (kind.value === 'notRecorded' && props.result ? props.result : t(`classification.${kind.value}`)))
</script>

<template>
  <span class="cls" :class="[`cls--${tone}`, { 'cls--compact': compact }]" :title="label ?? result ?? ''" :data-class="kind" data-testid="class-badge">
    <component :is="icon" :size="compact ? 12 : 13" :stroke-width="2.2" aria-hidden="true" class="cls__icon" />
    <span class="cls__text">{{ text }}</span>
  </span>
</template>

<style scoped>
.cls {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-inline-size: 100%;
  padding-block: 3px;
  padding-inline: 7px 9px;
  border-radius: 999px;
  font-size: 0.75rem;
  line-height: 1.3;
  font-weight: 600;
  white-space: nowrap;
  color: rgb(var(--cls));
  background: rgba(var(--cls), 0.1);
  box-shadow: inset 0 0 0 1px rgba(var(--cls), 0.32);
}
.cls--compact {
  padding-block: 2px;
  padding-inline: 6px 8px;
  font-size: 0.6875rem;
}
.cls__icon {
  flex: none;
}
.cls__text {
  overflow: hidden;
  text-overflow: ellipsis;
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
