<script setup lang="ts">
/**
 * The area's observations and its worklist (the required P0/P1/P2/S buildings of configs/study_area.yaml with the
 * method classes each accepts, by the core's rule), undo/redo of observation edits, selecting a building by its id (the
 * keyboard alternative to clicking it on the map), and "Apply observations": a new observation file in the fieldwork
 * format and a build of a new variant with it (the variant shown keeps its height model, seed and datasets).
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ClipboardCheck, LoaderCircle, Redo2, Undo2 } from '@lucide/vue'
import { computed, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, keys } from '@/features/study-area/api'
import { useStudyAreaData } from '@/features/study-area/data'
import LiveField from '@/features/study-area/LiveField.vue'
import { useAreaObservations } from '@/features/study-area/observationData'
import { useStudyAreaStore } from '@/features/study-area/store'

const emit = defineEmits<{ focusBuilding: [id: string] }>()
const { t, te } = useI18n()
const d = useStudyAreaData()
const store = useStudyAreaStore()
const qc = useQueryClient()
const { observations, worklist } = useAreaObservations()

const filter = ref<'missing' | 'all'>('missing')
const filters = computed(() => [
  { value: 'missing' as const, label: t('studyArea.observations.showMissing') },
  { value: 'all' as const, label: t('studyArea.observations.showAll') },
])
const items = computed(() => (worklist.data.value?.items ?? []).filter((i) => filter.value === 'all' || i.state !== 'done'))
const applying = ref(false)
const failure = shallowRef<unknown>(null)
const started = ref<string | null>(null)
const applyReason = computed(() => (!observations.data.value?.length ? t('studyArea.observations.applyNone') : !d.variant.value ? t('studyArea.observations.applyNoVariant') : null))

async function apply(): Promise<void> {
  applying.value = true
  failure.value = null
  try {
    const b = await areaApi.apply(d.areaName.value, d.variant.value)
    started.value = b.variant
    await qc.invalidateQueries({ queryKey: keys.builds(d.areaName.value) })
    store.tab = 'dataset'
  } catch (e) {
    failure.value = e
  } finally {
    applying.value = false
  }
}
function failureText(e: unknown): string {
  const i = errorInfo(e)
  return i.offline ? t('common.offline') : `${i.code ?? ''}: ${i.message}`
}
const h = store.history
/** keyboard alternative to clicking a building on the map: select it by its id */
const findId = ref('')
function find(): void {
  const id = findId.value.trim()
  if (id) emit('focusBuilding', id)
}
const methodName = (m: string) => (te(`studyArea.observation.methods.${m}`) ? t(`studyArea.observation.methods.${m}`) : m)
</script>

<template>
  <div class="ob">
    <div class="ob__bar">
      <button type="button" class="at-icon at-icon--sm" :disabled="!h.canUndo.value" :aria-label="t('studyArea.undo')" :title="`${t('studyArea.undo')} (Ctrl+Z)`" data-testid="undo" @click="h.undo()"><Undo2 :size="16" /></button>
      <button type="button" class="at-icon at-icon--sm" :disabled="!h.canRedo.value" :aria-label="t('studyArea.redo')" :title="`${t('studyArea.redo')} (Ctrl+Y)`" data-testid="redo" @click="h.redo()"><Redo2 :size="16" /></button>
      <span v-if="h.error.value" role="alert" class="at-note at-note--bad">{{ t('studyArea.undoFailed') }}</span>
    </div>

    <form class="ob__find" @submit.prevent="find">
      <LiveField v-model="findId" kind="text" ltr :label="t('studyArea.observations.findBuilding')" :hint="t('studyArea.observations.findHint')" placeholder="way/123" testid="find-building" />
      <div class="ob__go">
        <ExplainedAction :reason="findId.trim() ? null : t('studyArea.observations.findNeedId')">
          <button type="submit" class="at-btn at-btn--secondary at-btn--sm" :disabled="!findId.trim()" data-testid="find-building-go">{{ t('studyArea.observations.findGo') }}</button>
        </ExplainedAction>
      </div>
    </form>

    <section class="at-sec" aria-labelledby="ob-rec">
      <h3 id="ob-rec" class="at-sec__title">{{ t('studyArea.observations.recordedTitle') }}</h3>
      <QueryState :loading="observations.isLoading.value" :error="observations.error.value" :empty="!observations.data.value?.length" :empty-text="t('studyArea.observations.noneYet')" compact @retry="observations.refetch()">
        <ul class="ob__list" data-testid="observation-list">
          <li v-for="o in observations.data.value" :key="o.id">
            <button type="button" class="ob__row" @click="emit('focusBuilding', o.building_id)">
              <bdi dir="ltr" class="ob__id">{{ o.building_id }}</bdi>
              <bdi dir="ltr" class="ob__h num">{{ o.resulting_height_m != null ? `${o.resulting_height_m.toFixed(1)} m` : '—' }}</bdi>
              <span class="ob__meta">{{ methodName(o.method_class) }} · {{ t(`studyArea.category.${o.category}`, o.category ?? '') }}</span>
              <span class="ob__status">{{ t(`studyArea.observation.status.${o.status}`, o.status) }}</span>
            </button>
          </li>
        </ul>
      </QueryState>
      <div class="ob__act">
        <ExplainedAction :reason="applyReason">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!!applyReason || applying" :aria-busy="applying" data-testid="apply" @click="apply">
            <LoaderCircle v-if="applying" :size="15" class="at-spin" aria-hidden="true" />
            <ClipboardCheck v-else :size="15" aria-hidden="true" />{{ t('studyArea.observations.apply') }}
          </button>
        </ExplainedAction>
        <span class="at-note">{{ t('studyArea.observations.applyNote', { variant: d.variant.value }) }}</span>
      </div>
      <p v-if="started" class="at-note ob__ok" role="status">{{ t('studyArea.observations.started', { variant: started }) }}</p>
      <p v-if="failure" role="alert" class="at-note at-note--bad" data-testid="apply-error"><bdi dir="ltr">{{ failureText(failure) }}</bdi></p>
    </section>

    <section class="at-sec" aria-labelledby="ob-work">
      <h3 id="ob-work" class="at-sec__title">{{ t('studyArea.observations.worklistTitle') }}</h3>
      <QueryState :loading="worklist.isLoading.value" :error="worklist.error.value" compact @retry="worklist.refetch()">
        <template v-if="worklist.data.value">
          <p v-if="!worklist.data.value.configured" class="at-note">{{ t('studyArea.observations.noWorklist') }}</p>
          <template v-else>
            <p class="ob__prog" data-testid="worklist-progress">{{ t('studyArea.observations.progress', { observed: worklist.data.value.observed, listed: worklist.data.value.listed, insufficient: worklist.data.value.insufficient }) }}</p>
            <p class="at-note">{{ t('studyArea.observations.required', { p: worklist.data.value.required_priorities.join(', ') }) }}</p>
            <Segmented v-model="filter" :options="filters" :label="t('studyArea.observations.worklistTitle')" size="sm" />
            <ul class="ob__list">
              <li v-for="i in items" :key="i.building_id">
                <button type="button" class="ob__row" @click="emit('focusBuilding', i.building_id)">
                  <span class="at-tag ob__prio">{{ i.priority }}</span>
                  <bdi dir="ltr" class="ob__id">{{ i.building_id }}</bdi>
                  <span class="ob__meta">{{ i.accepted.map(methodName).join(' / ') }}</span>
                  <span class="ob__status" :class="`ob__status--${i.state}`">{{ t(`studyArea.observations.state.${i.state}`) }}</span>
                </button>
              </li>
            </ul>
          </template>
        </template>
      </QueryState>
    </section>
  </div>
</template>

<style scoped>
.ob {
  display: grid;
}
.ob__bar {
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 8px 12px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ob__find {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px 16px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.ob__find > :first-child {
  flex: 1;
}
.ob__go {
  padding-block-start: 21px;
}
.ob__list {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}
.ob__row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 8px;
  inline-size: 100%;
  padding: 7px 8px;
  margin-inline: -8px;
  border-radius: 8px;
  font-size: 0.8125rem;
  text-align: start;
  color: rgb(var(--v-theme-ink));
}
.ob__row:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.ob__id {
  font-weight: 500;
}
.ob__h {
  font-weight: 600;
}
.ob__meta {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ob__status {
  margin-inline-start: auto;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ob__status--done {
  color: rgb(var(--v-theme-success));
}
.ob__status--insufficient {
  color: rgb(var(--v-theme-warning));
}
.ob__prio {
  min-inline-size: 2rem;
  justify-content: center;
}
.ob__act {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}
.ob__ok {
  color: rgb(var(--v-theme-success));
}
.ob__prog {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
}
</style>
