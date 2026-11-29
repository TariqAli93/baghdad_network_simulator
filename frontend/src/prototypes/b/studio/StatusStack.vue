<script setup lang="ts">
/**
 * What the map shows right now, in one row at the top of the free map: the result's freshness (current, stale,
 * not simulated, running; or why there is none), the approximate preview with its "not ray-traced" label while it
 * replaces the result, an unsaved draft to restore, and the active tool's hint. The run, its classification and its
 * numbers live in the results sheet, not here (issue 11).
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Job } from '@/api/generated/model'
import { REFUSALS, type usePreview } from '@/features/preview/preview'
import { useStudioData } from '@/features/studio/data'
import { useDesign, type ResultKind } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import { useStudioStore } from '@/features/studio/store'

const props = defineProps<{ kind: ResultKind; job: Job | null; preview: ReturnType<typeof usePreview> | null; toolHint: string | null; liveBearing: { id: string; deg: number } | null }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const life = useLifecycle()

const missing = computed(() => Number(design.shownTraces.value?.missing ?? design.refusal.value?.details.missing ?? 0))
const estimate = computed(() => design.shownTraces.value?.estimate_seconds ?? null)
const run = computed(() => d.viewedRuns.value.find((r) => r.run_id === d.runId.value) ?? null)
const state = computed(() => {
  if (studio.view === 'run') return { tone: 'run', title: t('studio.result.run'), text: run.value ? (run.value.created_utc ?? '').slice(0, 16).replace('T', ' ') : '—' }
  const e = design.current.value
  switch (props.kind) {
    case 'current':
      return { tone: 'ok', title: t('studio.result.current'), text: e?.source === 'run' ? t('protoB.results.fromRunArrays') : t('studio.result.cache') }
    case 'stale':
      return { tone: 'stale', title: t('protoB.status.stale'), text: t('protoB.status.staleText', { n: missing.value }) }
    case 'not_simulated':
      return { tone: 'stale', title: t('protoB.status.notSimulated'), text: t('protoB.status.missing', { n: missing.value }) + (estimate.value ? ` · ${t('studio.result.estimate', { m: (estimate.value / 60).toFixed(1) })}` : '') }
    case 'running':
      return { tone: 'run', title: t('studio.result.running'), text: props.job ? t('studio.run.progress', { done: props.job.done, total: props.job.total }) : '' }
    case 'empty':
      return { tone: 'none', title: t('studio.result.empty'), text: '' }
    case 'no_carrier':
      return { tone: 'none', title: t('studio.result.noCarrier'), text: '' }
    case 'no_transmitter':
      return { tone: 'none', title: t('studio.result.noTransmitter'), text: '' }
    case 'invalid':
      return { tone: 'bad', title: t('studio.result.invalid'), text: '' }
    default:
      return { tone: 'none', title: t('studio.result.checking'), text: '' }
  }
})
const previewStatus = computed(() => {
  const p = props.preview
  if (!p) return null
  const s = p.state.value
  if (s === 'refused') {
    const c = (p.code.value ?? '').replace(/^placement_/, '')
    return (REFUSALS as readonly string[]).includes(c) ? t(`preview.refused.${c}`) : t('preview.state.refused')
  }
  if (s === 'ready') return t('preview.state.ready', { ms: p.latencyMs.value ?? '—' })
  if (s === 'error') return t('preview.state.error', { message: p.error.value ?? '' })
  return t(`preview.state.${s}`)
})
</script>

<template>
  <div class="ss" aria-live="polite">
    <div v-if="preview" class="chip chip--approx" data-testid="b-preview-badge" :title="t('preview.note')">
      <span class="chip__hatch" aria-hidden="true" />
      <strong>{{ t('preview.badge') }}</strong>
      <span>{{ t('protoB.status.notRayTraced') }}</span>
      <span class="chip__muted">· {{ previewStatus }}</span>
    </div>
    <div v-else class="chip" :class="`chip--${state.tone}`" role="status" data-testid="b-result-state" :data-kind="studio.view === 'run' ? 'run' : kind">
      <span class="chip__dot" aria-hidden="true" />
      <strong>{{ state.title }}</strong>
      <bdi v-if="state.text && studio.view === 'run'" dir="ltr" class="chip__text">{{ state.text }}</bdi>
      <span v-else-if="state.text" class="chip__text">{{ state.text }}</span>
      <button v-if="studio.view === 'run'" type="button" class="chip__act" @click="studio.view = 'design'">{{ t('studio.result.showDesign') }}</button>
    </div>
    <div v-if="life.draft.value" class="chip chip--stale" role="alert" data-testid="b-draft">
      <strong>{{ t('protoB.status.draft') }}</strong>
      <span class="chip__text"><bdi dir="ltr">{{ life.draft.value.updated_at.slice(0, 16).replace('T', ' ') }}</bdi><template v-if="life.draftOutdated.value"> · {{ t('studio.draft.outdated') }}</template></span>
      <button type="button" class="chip__act" @click="life.restoreDraft()">{{ t('studio.draft.restore') }}</button>
      <button type="button" class="chip__act chip__act--quiet" @click="life.dropDraft()">{{ t('studio.draft.discard') }}</button>
    </div>
    <div v-if="liveBearing" class="chip chip--ink"><strong><bdi dir="ltr">{{ liveBearing.id }}</bdi></strong> {{ t('protoB.status.bearing', { deg: liveBearing.deg }) }}</div>
    <div v-else-if="toolHint" class="chip chip--ink">{{ toolHint }}</div>
  </div>
</template>

<style scoped>
.ss {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-content: flex-start;
  gap: 8px;
  pointer-events: none;
}
.chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-inline-size: 100%;
  min-block-size: 36px;
  padding: 6px 14px;
  border-radius: 999px;
  font-size: 13px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
  color: rgb(var(--v-theme-ink));
  pointer-events: auto;
}
.chip strong {
  font-weight: 600;
  white-space: nowrap;
}
.chip__text {
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.chip__muted {
  color: rgb(var(--v-theme-ink-2));
}
.chip__dot {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  flex: none;
  background: rgb(var(--v-theme-ink-3));
}
.chip--ok .chip__dot {
  background: rgb(var(--v-theme-success));
}
.chip--stale {
  box-shadow: var(--b-elev-1), inset 0 0 0 1.5px rgb(var(--v-theme-stale));
}
.chip--stale .chip__dot {
  background: rgb(var(--v-theme-stale));
}
.chip--stale strong {
  color: rgb(var(--v-theme-stale));
}
.chip--run .chip__dot {
  background: rgb(var(--v-theme-info));
}
.chip--bad strong {
  color: rgb(var(--v-theme-error));
}
.chip--bad .chip__dot {
  background: rgb(var(--v-theme-error));
}
.chip--ink {
  background: rgb(var(--v-theme-ink));
  color: rgb(var(--v-theme-surface));
}
.chip--approx {
  border: 1.5px dashed rgb(var(--v-theme-warning));
  box-shadow: var(--b-elev-1);
}
.chip__hatch {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  flex: none;
  background: repeating-linear-gradient(45deg, rgb(var(--v-theme-warning)) 0 2px, transparent 2px 4px);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.chip__act {
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.chip__act:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.chip__act--quiet {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.chip__act:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
}
</style>
