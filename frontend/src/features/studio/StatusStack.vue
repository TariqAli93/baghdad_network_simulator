<script setup lang="ts">
/**
 * What the map shows right now, at the top of the free map (Atlas, issue 11): the result's freshness (current, stale,
 * not simulated, running, or why there is none) or the saved run being shown; the approximate preview with its
 * "not ray-traced" label while it replaces the result; a running simulation's real progress; unsaved edits kept as a
 * draft; the distribution preview and the profile's point being picked; the active tool's hint. Each said once: the
 * numbers and the classification live in the results sheet.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Job } from '@/api/generated/model'
import type { usePreview } from '@/features/preview/preview'
import PreviewBadge from '@/features/preview/PreviewBadge.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign, type ResultKind } from '@/features/studio/design'
import { useLifecycle } from '@/features/studio/lifecycle'
import RunProgress from '@/features/studio/RunProgress.vue'
import { useStudioStore } from '@/features/studio/store'
import { ltr, minutes } from '@/features/studio/text'

const props = defineProps<{
  kind: ResultKind
  job: Job | null
  preview: ReturnType<typeof usePreview> | null
  toolHint: string | null
  liveBearing: { id: string; deg: number } | null
  planCounts: { station: number; unplaced: number; candidate: number } | null
}>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const life = useLifecycle()

const missing = computed(() => Number(design.shownTraces.value?.missing ?? design.refusal.value?.details.missing ?? 0))
const estimate = computed(() => design.shownTraces.value?.estimate_seconds ?? null)
const run = computed(() => d.viewedRuns.value.find((r) => r.run_id === d.runId.value) ?? null)
const state = computed(() => {
  const e = design.current.value
  switch (props.kind) {
    case 'current':
      return { tone: 'ok', title: t('studio.result.current'), text: e?.source === 'run' ? t('studio.result.fromRun', { run: ltr(e.run_id ?? '') }) : t('studio.result.cache') }
    case 'stale':
      return { tone: 'stale', title: t('studio.status.stale'), text: t('studio.status.staleText', { n: missing.value }) }
    case 'not_simulated':
      return { tone: 'stale', title: t('studio.status.notSimulated'), text: t('studio.status.missing', { n: missing.value }) + (estimate.value ? ` · ${t('studio.result.estimate', { m: ltr((estimate.value / 60).toFixed(1)) })}` : '') }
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
const running = computed(() => (props.job && ['queued', 'running', 'cancelling'].includes(props.job.state) ? props.job : null))
</script>

<template>
  <div class="ss">
    <PreviewBadge
      v-if="preview"
      :state="preview.state.value"
      :latency-ms="preview.latencyMs.value"
      :code="preview.code.value"
      :error="preview.error.value"
      :los-rule="preview.info.value?.los_rule ?? null"
    />
    <div v-else-if="studio.view === 'run'" class="chip chip--run" data-testid="run-banner" :data-run="d.runId.value" :title="d.runId.value">
      <span class="chip__dot" aria-hidden="true" />
      <strong>{{ t('studio.result.run') }}</strong>
      <bdi dir="ltr" class="chip__text">{{ run ? minutes(run.created_utc) : d.runId.value || '—' }}</bdi>
      <span v-if="d.foreignRun.value" class="chip__warn" data-testid="foreign-run">{{ t('studio.result.foreignRun') }}</span>
      <button type="button" class="chip__act" data-testid="show-design" @click="studio.view = 'design'">{{ t('studio.result.showDesign') }}</button>
    </div>
    <div v-else class="chip" :class="`chip--${state.tone}`" role="status" data-testid="result-state" :data-kind="kind">
      <span class="chip__dot" aria-hidden="true" />
      <strong>{{ state.title }}</strong>
      <span v-if="state.text" class="chip__text">{{ state.text }}</span>
    </div>

    <RunProgress v-if="running" :job="running" />

    <div v-if="life.draft.value" class="chip chip--stale" role="alert" data-testid="draft-banner">
      <strong>{{ t('studio.status.draft') }}</strong>
      <span class="chip__text">{{ t('studio.draft.found', { time: ltr(minutes(life.draft.value.updated_at)) }) }}<template v-if="life.draftOutdated.value"> {{ t('studio.draft.outdated') }}</template></span>
      <button type="button" class="chip__act" data-testid="draft-restore" @click="life.restoreDraft()">{{ t('studio.draft.restore') }}</button>
      <button type="button" class="chip__act chip__act--quiet" data-testid="draft-discard" @click="life.dropDraft()">{{ t('studio.draft.discard') }}</button>
    </div>

    <div v-if="planCounts" class="chip chip--plan" role="status" data-testid="plan-preview-legend" :data-points="planCounts.station + planCounts.unplaced + planCounts.candidate">
      <span class="chip__hatch" aria-hidden="true" />
      <strong>{{ t('studio.distribute.previewLabel') }}</strong>
      <span class="chip__text">{{ t('studio.distribute.previewCounts', planCounts) }}</span>
    </div>

    <div v-if="studio.profile && !studio.profile.point" class="chip chip--ink" role="status" data-testid="profile-pick-hint">{{ t('studio.profile.pickOn', { station: ltr(studio.profile.stationId) }) }}</div>
    <div v-else-if="liveBearing" class="chip chip--ink" role="status"><strong><bdi dir="ltr">{{ liveBearing.id }}</bdi></strong> {{ t('studio.status.bearing', { deg: ltr(liveBearing.deg) }) }}</div>
    <div v-else-if="toolHint" class="chip chip--ink" role="status" data-testid="tool-hint">{{ toolHint }}</div>
  </div>
</template>

<style scoped>
.ss {
  display: flex;
  flex-wrap: wrap;
  align-content: flex-start;
  justify-content: center;
  gap: 8px;
  pointer-events: none;
}
.chip {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  max-inline-size: 100%;
  min-block-size: 36px;
  padding: 6px 14px;
  border-radius: 18px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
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
.chip__warn {
  color: rgb(var(--v-theme-warning));
  font-weight: 500;
}
.chip__dot {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  background: rgb(var(--v-theme-ink-3));
}
.chip--ok .chip__dot {
  background: rgb(var(--v-theme-success));
}
.chip--stale {
  box-shadow: var(--bns-elev-1), inset 0 0 0 1.5px rgb(var(--v-theme-stale));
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
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.chip--plan {
  box-shadow: var(--bns-elev-1), inset 0 0 0 1.5px rgb(var(--v-theme-ink-2));
}
.chip__hatch {
  flex: none;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  box-shadow: inset 0 0 0 2px rgb(var(--v-theme-ink-2));
}
.chip__act {
  padding: 2px 8px;
  border-radius: 999px;
  font-weight: 600;
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.6);
  text-underline-offset: 3px;
}
.chip__act:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.chip__act--quiet {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
</style>
