<script setup lang="ts">
/**
 * Stage 5, Results: where the results sheet's numbers come from. This design (evaluated from the path-gain cache when
 * every trace exists; stale after an edit) or one of the experiment's saved runs (immutable records, newest first; a run
 * opened from the Projects screen that is not of this experiment is listed and marked). Choosing one shows it on the
 * map and in the results sheet; the printable report of a run opens from its row.
 */
import { FileText } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import StateBlock from '@/components/StateBlock.vue'
import { useStudioData } from '@/features/studio/data'
import type { ResultKind } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import { minutes } from '@/features/studio/text'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ kind: ResultKind }>()
const emit = defineEmits<{ simulate: [] }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const ui = useUiStore()
const designState = computed(() =>
  props.kind === 'current'
    ? t('studio.result.current')
    : props.kind === 'stale'
      ? t('studio.status.stale')
      : props.kind === 'not_simulated'
        ? t('studio.status.notSimulated')
        : props.kind === 'running'
          ? t('studio.result.running')
          : t('studio.runs.noResult'),
)
function show(run: string | null): void {
  if (run) {
    studio.runId = run
    studio.view = 'run'
  } else studio.view = 'design'
}
function onKey(e: KeyboardEvent, run: string | null): void {
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    show(run)
  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    const rows = [...((e.currentTarget as HTMLElement).parentElement?.querySelectorAll<HTMLElement>('[role="option"]') ?? [])]
    const next = rows[rows.indexOf(e.currentTarget as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1)]
    if (next) {
      e.preventDefault()
      next.focus()
    }
  }
}
const report = (id: string) => `/api/v1/runs/${encodeURIComponent(id)}/report?lang=${ui.lang === 'en' ? 'en' : 'ar'}`
</script>

<template>
  <div class="rn" data-testid="runs-sheet">
    <p class="at-note rn__note">{{ t('studio.runs.note') }}</p>
    <ul class="rn__list" role="listbox" :aria-label="t('studio.runs.label')">
      <li role="option" tabindex="0" class="rn__row" :class="{ 'rn__row--on': studio.view === 'design' }" :aria-selected="studio.view === 'design'" data-testid="source-design" @click="show(null)" @keydown="(e) => onKey(e, null)">
        <span class="rn__mark" :class="`rn__mark--${kind === 'current' ? 'ok' : kind === 'stale' || kind === 'not_simulated' ? 'stale' : kind === 'running' ? 'run' : 'none'}`" aria-hidden="true" />
        <span class="rn__main">
          <span class="rn__title">{{ t('studio.result.design') }}</span>
          <span class="rn__sub">{{ designState }}</span>
        </span>
      </li>
      <li
        v-for="r in d.viewedRuns.value"
        :key="r.run_id"
        role="option"
        tabindex="0"
        class="rn__row"
        :class="{ 'rn__row--on': studio.view === 'run' && d.runId.value === r.run_id }"
        :aria-selected="studio.view === 'run' && d.runId.value === r.run_id"
        :data-run="r.run_id"
        @click="show(r.run_id)"
        @keydown="(e) => onKey(e, r.run_id)"
      >
        <span class="rn__mark rn__mark--saved" aria-hidden="true" />
        <span class="rn__main">
          <span class="rn__title"><bdi dir="ltr" class="num">{{ minutes(r.created_utc) }}</bdi></span>
          <span class="rn__sub"><bdi dir="ltr">{{ r.profile ?? '' }} · {{ r.backend }}</bdi><template v-if="d.foreignRun.value === r.run_id"> · {{ t('studio.result.foreignRun') }}</template></span>
          <bdi dir="ltr" class="rn__id">{{ r.run_id }}</bdi>
        </span>
      </li>
    </ul>
    <p v-if="studio.view === 'run' && d.runId.value" class="rn__foot">
      <a class="at-btn at-btn--secondary at-btn--sm" :href="report(d.runId.value)" target="_blank" rel="noopener" data-testid="run-report-link"><FileText :size="15" aria-hidden="true" />{{ t('studio.runs.report') }}</a>
    </p>
    <StateBlock v-if="!d.viewedRuns.value.length" kind="empty" :title="t('studio.results.noRun')" :text="t('studio.results.noRunText')" compact class="rn__state">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="emit('simulate')">{{ t('studio.results.goSimulate') }}</button>
    </StateBlock>
  </div>
</template>

<style scoped>
.rn__note {
  padding: 12px 16px 0;
}
.rn__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
  padding: 8px;
}
.rn__row {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
}
.rn__row:hover {
  background: rgba(var(--v-theme-ink), 0.045);
}
.rn__row--on,
.rn__row--on:hover {
  background: rgb(var(--v-theme-selected-bg));
}
.rn__row--on::before {
  content: '';
  position: absolute;
  inset-block: 10px;
  inset-inline-start: 0;
  inline-size: 3px;
  border-radius: 2px;
  background: rgb(var(--v-theme-ink));
}
.rn__row:focus-visible {
  outline-offset: -2px;
}
.rn__mark {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  margin-block-start: 5px;
  border-radius: 50%;
  background: rgb(var(--v-theme-ink-3));
}
.rn__mark--ok {
  background: rgb(var(--v-theme-success));
}
.rn__mark--stale {
  background: rgb(var(--v-theme-stale));
}
.rn__mark--run,
.rn__mark--saved {
  background: rgb(var(--v-theme-info));
}
.rn__main {
  display: grid;
  flex: 1;
  gap: 2px;
  min-inline-size: 0;
}
.rn__title {
  font-size: 0.875rem;
  font-weight: 600;
}
.rn__sub {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.rn__id {
  justify-self: start;
  max-inline-size: 100%;
  font-size: 0.6875rem;
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
.rn__foot {
  padding: 0 16px 12px;
}
.rn__state {
  margin: 4px 16px 16px;
}
</style>
