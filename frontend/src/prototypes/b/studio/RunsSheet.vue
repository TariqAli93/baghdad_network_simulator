<script setup lang="ts">
/**
 * Stage 5, Results: where the results sheet's numbers come from. This design (evaluated from the path-gain cache when
 * every trace exists; stale after an edit) or one of the experiment's saved runs (immutable records, newest first).
 * Choosing one shows it on the map and in the results sheet.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useStudioData } from '@/features/studio/data'
import type { ResultKind } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'

import StateBlock from '../ui/StateBlock.vue'

const props = defineProps<{ kind: ResultKind }>()
const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const designState = computed(() =>
  props.kind === 'current' ? t('studio.result.current') : props.kind === 'stale' ? t('protoB.status.stale') : props.kind === 'not_simulated' ? t('protoB.status.notSimulated') : t('protoB.runs.noResult'),
)
function show(run: string | null): void {
  if (run) {
    studio.runId = run
    studio.view = 'run'
  } else studio.view = 'design'
}
</script>

<template>
  <div class="rn" data-testid="b-runs-sheet">
    <ul class="rn__list" role="listbox" :aria-label="t('protoB.runs.label')">
      <li role="option" tabindex="0" class="rn__row" :class="{ 'rn__row--on': studio.view === 'design' }" :aria-selected="studio.view === 'design'" @click="show(null)" @keydown.enter.prevent="show(null)">
        <span class="rn__mark" :class="`rn__mark--${kind === 'current' ? 'ok' : kind === 'stale' || kind === 'not_simulated' ? 'stale' : 'none'}`" aria-hidden="true" />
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
        @keydown.enter.prevent="show(r.run_id)"
      >
        <span class="rn__mark rn__mark--run" aria-hidden="true" />
        <span class="rn__main">
          <span class="rn__title"><bdi dir="ltr" class="b-num">{{ (r.created_utc ?? '').slice(0, 16).replace('T', ' ') }}</bdi></span>
          <span class="rn__sub"><bdi dir="ltr">{{ r.profile ?? '' }} · {{ r.backend }}</bdi><template v-if="d.foreignRun.value === r.run_id"> · {{ t('studio.result.foreignRun') }}</template></span>
          <bdi dir="ltr" class="rn__id">{{ r.run_id }}</bdi>
        </span>
      </li>
    </ul>
    <StateBlock v-if="!d.viewedRuns.value.length" kind="empty" :title="t('studio.results.noRun')" :text="t('protoB.results.noRunText')" compact class="b-inset" />
  </div>
</template>

<style scoped>
.rn__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
  padding: 8px;
}
.rn__row {
  position: relative;
  display: flex;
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
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: -2px;
}
.rn__mark {
  inline-size: 10px;
  block-size: 10px;
  margin-block-start: 5px;
  border-radius: 50%;
  flex: none;
  background: rgb(var(--v-theme-ink-3));
}
.rn__mark--ok {
  background: rgb(var(--v-theme-success));
}
.rn__mark--stale {
  background: rgb(var(--v-theme-stale));
}
.rn__mark--run {
  background: rgb(var(--v-theme-info));
}
.rn__main {
  display: grid;
  gap: 2px;
  min-inline-size: 0;
}
.rn__title {
  font-size: 14px;
  font-weight: 600;
}
.rn__sub {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-2));
}
.rn__id {
  justify-self: start;
  max-inline-size: 100%;
  font-size: 11px;
  color: rgb(var(--v-theme-ink-3));
  overflow-wrap: anywhere;
}
</style>
