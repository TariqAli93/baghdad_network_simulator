<script setup lang="ts">
/**
 * The trace caption in the map's top rail: what the raster on the map is, in one line, as an instrument labels its
 * trace: freshness, layer, carrier and source (evaluated from the path-gain cache, recorded arrays of a run, a saved
 * run), or why there is none. An approximate preview replaces it with its own hatched label that always says it is
 * not ray-traced. The classification is not repeated here (the results bay and its folded strip carry it).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Job } from '@/api/generated/model'
import { REFUSALS, type LosRule, type PreviewState } from '@/features/preview/preview'
import { useDesign, type ResultKind } from '@/features/studio/design'

const props = defineProps<{
  kind: ResultKind
  job: Job | null
  view: 'design' | 'run'
  runId: string
  runText: string | null
  foreign: boolean
  layer: string | null
  carrier: string
  preview: { state: PreviewState; latencyMs: number | null; code: string | null; error: string | null; losRule: LosRule | null } | null
}>()
const emit = defineEmits<{ design: [] }>()
const { t } = useI18n()
const design = useDesign()

const missing = computed(() => Number(design.shownTraces.value?.missing ?? design.refusal.value?.details.missing ?? 0))
const estimate = computed(() => design.shownTraces.value?.estimate_seconds ?? null)
const tone = computed(() => {
  if (props.view === 'run' || props.kind === 'current') return 'ok'
  if (props.kind === 'stale' || props.kind === 'not_simulated') return 'stale'
  if (props.kind === 'invalid') return 'bad'
  if (props.kind === 'running') return 'run'
  return 'idle'
})
const state = computed(() => {
  if (props.view === 'run') return t('studio.result.run')
  switch (props.kind) {
    case 'current':
      return t('studio.result.current')
    case 'stale':
      return t('protoA.caption.stale')
    case 'not_simulated':
      return t('protoA.caption.notSimulated')
    case 'running':
      return t('studio.result.running')
    default:
      return null
  }
})
const detail = computed(() => {
  if (props.view === 'run') return null
  const e = design.current.value
  switch (props.kind) {
    case 'current':
      return e?.source === 'run' ? t('studio.result.fromRun', { run: e.run_id ?? '' }) : t('studio.result.cache')
    case 'stale':
      return t('studio.result.stale', { n: missing.value })
    case 'not_simulated':
      return t('studio.result.notSimulated', { n: missing.value }) + (estimate.value ? ` · ${t('studio.result.estimate', { m: (estimate.value / 60).toFixed(1) })}` : '')
    case 'running':
      return props.job ? t('studio.run.progress', { done: props.job.done, total: props.job.total }) : null
    case 'empty':
      return t('studio.result.empty')
    case 'no_carrier':
      return t('studio.result.noCarrier')
    case 'no_transmitter':
      return t('studio.result.noTransmitter')
    case 'invalid':
      return t('studio.result.invalid')
    default:
      return t('studio.result.checking')
  }
})
const previewStatus = computed(() => {
  const p = props.preview
  if (!p) return ''
  switch (p.state) {
    case 'refused': {
      const c = (p.code ?? '').replace(/^placement_/, '')
      return (REFUSALS as readonly string[]).includes(c) ? t(`preview.refused.${c}`) : t('preview.state.refused')
    }
    case 'ready':
      return t('preview.state.ready', { ms: p.latencyMs ?? '—' })
    case 'error':
      return t('preview.state.error', { message: p.error ?? '' })
    default:
      return t(`preview.state.${p.state}`)
  }
})
</script>

<template>
  <div v-if="preview" class="cap cap--preview" :class="{ 'cap--alert': preview.state === 'refused' || preview.state === 'error' }" role="status" data-testid="preview-badge" :title="t('preview.note')">
    <span class="cap__hatch" aria-hidden="true" />
    <span class="cap__state">{{ t('preview.badge') }}</span>
    <span class="cap__sep" aria-hidden="true" />
    <span class="cap__strong">{{ t('preview.detail') }}</span>
    <span class="cap__sep" aria-hidden="true" />
    <span class="cap__detail" aria-live="polite">{{ previewStatus }}</span>
    <span v-if="preview.losRule" class="cap__detail cap__detail--muted">· {{ t(`preview.losRule.${preview.losRule}`) }}</span>
    <span class="tw:sr-only">{{ t('preview.note') }}</span>
  </div>
  <div v-else class="cap" :class="`cap--${tone}`" role="status" data-testid="result-state" :data-kind="view === 'run' ? 'run' : kind">
    <span class="cap__dot" aria-hidden="true" />
    <span v-if="state" class="cap__state">{{ state }}</span>
    <template v-if="layer && (view === 'run' || kind === 'current' || kind === 'stale')">
      <span class="cap__sep" aria-hidden="true" />
      <span class="cap__strong">{{ t(`studio.layers.${layer}`) }}</span>
      <bdi v-if="carrier" dir="ltr" class="q cap__carrier">{{ carrier }}</bdi>
    </template>
    <template v-if="detail">
      <span class="cap__sep" aria-hidden="true" />
      <span class="cap__detail">{{ detail }}</span>
    </template>
    <template v-if="view === 'run'">
      <span class="cap__sep" aria-hidden="true" />
      <bdi dir="ltr" class="q cap__detail" :title="runId" data-testid="run-banner">{{ runText ?? runId }}</bdi>
      <span v-if="foreign" class="cap__detail cap__detail--warn" data-testid="foreign-run">{{ t('studio.result.foreignRun') }}</span>
      <button type="button" class="cap__link" @click="emit('design')">{{ t('studio.result.showDesign') }}</button>
    </template>
  </div>
</template>

<style scoped>
.cap {
  --c: var(--v-theme-ink-3);
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  block-size: 100%;
  padding-inline: 8px;
  font-size: var(--ia-fs-caption);
  white-space: nowrap;
  overflow: hidden;
  box-shadow: inset 3px 0 0 rgb(var(--c));
}
.cap:dir(rtl) {
  box-shadow: inset -3px 0 0 rgb(var(--c));
}
.cap--ok {
  --c: var(--v-theme-success);
}
.cap--stale {
  --c: var(--v-theme-stale);
}
.cap--bad {
  --c: var(--v-theme-error);
}
.cap--run {
  --c: var(--v-theme-primary);
}
.cap__dot {
  inline-size: 7px;
  block-size: 7px;
  flex: none;
  border-radius: 50%;
  background: rgb(var(--c));
}
.cap--stale .cap__dot {
  background: transparent;
  box-shadow: inset 0 0 0 1.5px rgb(var(--c));
}
.cap__state {
  font-weight: 600;
  color: rgb(var(--c));
}
.cap--idle .cap__state,
.cap--ok .cap__state {
  color: rgb(var(--v-theme-ink));
}
.cap__sep {
  inline-size: 1px;
  block-size: 12px;
  flex: none;
  background: rgb(var(--v-theme-border-strong));
}
.cap__strong {
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.cap__carrier {
  font-size: var(--ia-fs-caption);
}
.cap__detail {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-2));
}
.cap__detail.q {
  font-size: var(--ia-fs-caption);
}
.cap__detail--muted {
  color: rgb(var(--v-theme-ink-3));
}
.cap__detail--warn {
  color: rgb(var(--v-theme-warning));
}
.cap__link {
  flex: none;
  color: rgb(var(--v-theme-primary));
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 2px;
}
.cap--preview {
  --c: var(--v-theme-warning);
  color: rgb(var(--v-theme-ink));
  background: repeating-linear-gradient(135deg, color-mix(in srgb, rgb(var(--v-theme-warning)) 14%, transparent) 0 6px, transparent 6px 12px);
}
.cap--alert {
  --c: var(--v-theme-error);
}
.cap__hatch {
  inline-size: 10px;
  block-size: 10px;
  flex: none;
  border: 1px solid rgb(var(--c));
  background: repeating-linear-gradient(45deg, rgb(var(--c)) 0 2px, transparent 2px 4px);
}
</style>
