<script setup lang="ts">
/**
 * The label every approximate preview carries while it is on the map: "Approximate preview (TR 38.901 + footprint
 * blockage), not ray-traced", with the preview's state (waiting, estimating, refused placement, measured latency).
 * A preview is never a result: the badge says so wherever the preview raster is shown, and it never shows a coverage
 * figure. The dashed warning outline and the hatch set it apart from the classification badges of ray-traced runs.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { REFUSALS, type LosRule, type PreviewState } from '@/features/preview/preview'

const props = defineProps<{
  state: PreviewState
  latencyMs?: number | null
  code?: string | null
  error?: string | null
  losRule?: LosRule | null
  compact?: boolean
}>()
const { t } = useI18n()

const status = computed(() => {
  switch (props.state) {
    case 'refused': {
      const c = (props.code ?? '').replace(/^placement_/, '')
      return (REFUSALS as readonly string[]).includes(c) ? t(`preview.refused.${c}`) : t('preview.state.refused')
    }
    case 'ready':
      return t('preview.state.ready', { ms: props.latencyMs ?? '—' })
    case 'error':
      return t('preview.state.error', { message: props.error ?? '' })
    default:
      return t(`preview.state.${props.state}`)
  }
})
const alert = computed(() => props.state === 'refused' || props.state === 'error')
</script>

<template>
  <div class="pv" :class="{ 'pv--alert': alert }" :title="t('preview.note')" data-testid="preview-badge">
    <span class="pv__line">
      <span class="pv__hatch" aria-hidden="true" />
      <strong class="pv__name">{{ t('preview.badge') }}</strong>
      <span class="pv__detail">· {{ t('preview.detail') }}</span>
    </span>
    <span class="pv__sr">{{ t('preview.note') }}</span>
    <span v-if="!compact" class="pv__status" role="status" aria-live="polite">{{ status }}<template v-if="losRule"> · {{ t(`preview.losRule.${losRule}`) }}</template></span>
  </div>
</template>

<style scoped>
.pv {
  --pv: var(--v-theme-warning);
  display: inline-grid;
  gap: 2px;
  max-inline-size: 100%;
  padding: 6px 14px;
  border-radius: 18px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1), inset 0 0 0 1.5px rgb(var(--pv));
  pointer-events: auto;
}
.pv--alert {
  --pv: var(--v-theme-error);
}
.pv__line {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.pv__hatch {
  flex: none;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  background: repeating-linear-gradient(45deg, rgb(var(--pv)) 0 2px, transparent 2px 4px);
  box-shadow: inset 0 0 0 1px rgb(var(--pv));
}
.pv__name {
  font-weight: 600;
  white-space: nowrap;
}
.pv__detail {
  overflow: hidden;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  text-overflow: ellipsis;
}
.pv__status {
  padding-inline-start: 20px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.pv--alert .pv__status {
  color: rgb(var(--v-theme-error));
}
.pv__sr {
  position: absolute;
  inline-size: 1px;
  block-size: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
</style>
