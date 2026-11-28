<script setup lang="ts">
/**
 * The label every approximate preview carries while it is on the map: "Approximate preview (TR 38.901 + footprint
 * blockage), not ray-traced", with the preview's state (waiting, estimating, refused placement, measured latency).
 * A preview is never a result: the badge says so wherever the preview raster is shown, and it never shows a coverage
 * figure. The dashed outline sets it apart from the classification badges of ray-traced runs.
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
  <div class="pv tw:inline-flex tw:max-w-full tw:flex-col tw:gap-0.5 tw:rounded-sm tw:px-2 tw:py-1" :class="{ 'pv--alert': alert }" :title="t('preview.note')" data-testid="preview-badge">
    <span class="tw:inline-flex tw:min-w-0 tw:items-center tw:gap-1.5 tw:text-2xs tw:font-semibold">
      <span class="pv__mark" aria-hidden="true" />
      <span class="tw:truncate">{{ t('preview.badge') }}</span>
      <span class="tw:truncate tw:font-normal">· {{ t('preview.detail') }}</span>
    </span>
    <span class="tw:sr-only">{{ t('preview.note') }}</span>
    <span v-if="!compact" class="tw:text-2xs" role="status" aria-live="polite">{{ status }}</span>
    <span v-if="!compact && losRule" class="pv__muted tw:text-2xs">{{ t(`preview.losRule.${losRule}`) }}</span>
  </div>
</template>

<style scoped>
.pv {
  --pv: var(--v-theme-warning);
  color: rgb(var(--v-theme-on-surface));
  background: rgb(var(--pv) / 0.12);
  border: 1px dashed rgb(var(--pv) / 0.85);
}
.pv--alert {
  --pv: var(--v-theme-error);
}
.pv__mark {
  inline-size: 8px;
  block-size: 8px;
  flex: none;
  border-radius: 1px;
  background: repeating-linear-gradient(45deg, rgb(var(--pv)) 0 2px, transparent 2px 4px);
  border: 1px solid rgb(var(--pv));
}
.pv__muted {
  opacity: 0.75;
}
</style>
