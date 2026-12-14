<script setup lang="ts">
/**
 * The next step of the Studio's workflow (stages.ts nextStep), at the top of the stage sheet: what is missing or what
 * to do next, in plain words, and a button to the stage where it is done when that is not the one shown. A selected
 * carrier without a transmitting station also offers the Carriers stage (deselect it); a design ready to run offers
 * Simulate (secondary: the command bar holds the primary Simulate); a complete workflow offers Analysis and Reports.
 * Nothing is decided here: the page passes the guide and acts on the events.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Guide, StageId } from '@/features/studio/stages'

const props = defineProps<{ guide: Guide | null; stage: StageId; canSimulate: boolean }>()
const emit = defineEmits<{ go: [stage: StageId]; simulate: [] }>()
const { t } = useI18n()

const callout = { missing: 'at-callout--warn', warn: 'at-callout--warn', next: '', done: '' } as const
const hasActions = computed(() => {
  const g = props.guide
  if (!g) return false
  return g.stage !== props.stage || g.key === 'silent' || g.key === 'complete' || (g.key === 'simulate' && props.canSimulate)
})
const goTo = (stage: StageId) => t('studio.guide.goTo', { stage: t(`studio.stage.${stage}`) })
</script>

<template>
  <div v-if="props.guide" class="guide at-callout" :class="callout[props.guide.tone]" role="status" data-testid="stage-guide" :data-key="props.guide.key" :data-stage="props.guide.stage">
    <p class="guide__text">
      <strong class="guide__label">{{ t(`studio.guide.${props.guide.tone}`) }}:</strong>
      {{ t(`studio.guide.${props.guide.key}`, props.guide.values) }}
    </p>
    <div v-if="hasActions" class="guide__actions">
      <button v-if="props.guide.key === 'simulate' && props.canSimulate" type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="guide-simulate" @click="emit('simulate')">{{ t('studio.guide.simulateAction') }}</button>
      <button v-else-if="props.guide.stage !== props.stage" type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="guide-go" @click="emit('go', props.guide.stage)">{{ goTo(props.guide.stage) }}</button>
      <button v-if="props.guide.key === 'silent' && props.stage !== 'carriers'" type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="guide-go-carriers" @click="emit('go', 'carriers')">{{ goTo('carriers') }}</button>
      <template v-if="props.guide.key === 'complete'">
        <RouterLink to="/analysis" class="at-btn at-btn--secondary at-btn--sm" data-testid="guide-analysis">{{ t('studio.guide.openAnalysis') }}</RouterLink>
        <RouterLink to="/reports" class="at-btn at-btn--quiet at-btn--sm" data-testid="guide-reports">{{ t('studio.guide.openReports') }}</RouterLink>
      </template>
    </div>
  </div>
</template>

<style scoped>
.guide {
  display: grid;
  gap: 8px;
  margin: 12px 16px 4px;
}
.guide__text {
  margin: 0;
}
.guide__label {
  font-weight: 600;
}
.guide__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
