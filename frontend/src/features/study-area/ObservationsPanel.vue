<script setup lang="ts">
/**
 * The area's observations and its worklist (the required P0/P1/P2/S buildings of configs/study_area.yaml with
 * the method classes each accepts, by the core's rule), undo/redo of observation edits, and "Apply observations":
 * a new observation file in the fieldwork format and a build of a new variant with it (the variant shown keeps
 * its height model, seed and datasets).
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ClipboardCheck, Redo2, Undo2 } from '@lucide/vue'
import { computed, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import QueryState from '@/features/projects/QueryState.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, keys } from '@/features/study-area/api'
import { useStudyAreaData } from '@/features/study-area/data'
import { useAreaObservations } from '@/features/study-area/observationData'
import { useStudyAreaStore } from '@/features/study-area/store'

const emit = defineEmits<{ focusBuilding: [id: string] }>()
const { t } = useI18n()
const d = useStudyAreaData()
const store = useStudyAreaStore()
const qc = useQueryClient()
const { observations, worklist } = useAreaObservations()

const filter = ref<'missing' | 'all'>('missing')
const items = computed(() => (worklist.data.value?.items ?? []).filter((i) => filter.value === 'all' || i.state !== 'done'))
const applying = ref(false)
const failure = shallowRef<unknown>(null)
const started = ref<string | null>(null)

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
</script>

<template>
  <div class="tw:grid tw:gap-0 tw:text-xs">
    <div class="tw:flex tw:items-center tw:gap-1 tw:border-b tw:border-line tw:px-3 tw:py-1.5">
      <v-btn icon size="small" variant="text" :disabled="!h.canUndo.value" :aria-label="t('studyArea.undo')" :title="`${t('studyArea.undo')} (Ctrl+Z)`" data-testid="undo" @click="h.undo()"><Undo2 :size="16" /></v-btn>
      <v-btn icon size="small" variant="text" :disabled="!h.canRedo.value" :aria-label="t('studyArea.redo')" :title="`${t('studyArea.redo')} (Ctrl+Y)`" data-testid="redo" @click="h.redo()"><Redo2 :size="16" /></v-btn>
      <span v-if="h.error.value" role="alert" class="tw:text-2xs tw:text-bad">{{ t('studyArea.undoFailed') }}</span>
    </div>

    <form class="tw:flex tw:items-center tw:gap-2 tw:border-b tw:border-line tw:px-3 tw:py-2" @submit.prevent="find">
      <v-text-field v-model="findId" :label="t('studyArea.observations.findBuilding')" :hint="t('studyArea.observations.findHint')" persistent-hint density="compact" dir="ltr" spellcheck="false" data-testid="find-building" />
      <v-btn type="submit" size="small" variant="outlined" :disabled="!findId.trim()" data-testid="find-building-go">{{ t('studyArea.observations.findGo') }}</v-btn>
    </form>

    <section class="tw:grid tw:gap-1.5 tw:border-b tw:border-line tw:px-3 tw:py-2.5" :aria-label="t('studyArea.observations.recordedTitle')">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.observations.recordedTitle') }}</h3>
      <QueryState :loading="observations.isLoading.value" :error="observations.error.value" :empty="!observations.data.value?.length" :empty-text="t('studyArea.observations.noneYet')" compact @retry="observations.refetch()">
        <ul class="tw:list-none tw:grid tw:gap-0.5 tw:ps-0" data-testid="observation-list">
          <li v-for="o in observations.data.value" :key="o.id" class="tw:flex tw:items-baseline tw:gap-2">
            <button type="button" class="tw:min-w-0 tw:truncate tw:text-start" @click="emit('focusBuilding', o.building_id)"><bdi dir="ltr" class="mono tw:text-2xs!">{{ o.building_id }}</bdi></button>
            <span class="num tw:text-2xs">{{ o.resulting_height_m != null ? `${o.resulting_height_m.toFixed(1)} m` : '—' }}</span>
            <span class="tw:text-2xs tw:text-ink-3">{{ t(`studyArea.observation.methods.${o.method_class}`) }} · {{ t(`studyArea.category.${o.category}`, o.category ?? '') }}</span>
            <span class="tw:ms-auto tw:text-2xs tw:text-ink-3">{{ t(`studyArea.observation.status.${o.status}`, o.status) }}</span>
          </li>
        </ul>
      </QueryState>
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <v-btn color="primary" size="small" :disabled="!observations.data.value?.length || !d.variant.value || applying" :loading="applying" data-testid="apply" @click="apply">
          <ClipboardCheck :size="14" class="tw:me-1" />{{ t('studyArea.observations.apply') }}
        </v-btn>
        <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observations.applyNote', { variant: d.variant.value }) }}</span>
      </div>
      <p v-if="started" class="tw:text-2xs tw:text-ok" role="status">{{ t('studyArea.observations.started', { variant: started }) }}</p>
      <p v-if="failure" role="alert" class="tw:text-2xs tw:text-bad" data-testid="apply-error"><bdi dir="ltr" class="mono">{{ failureText(failure) }}</bdi></p>
    </section>

    <section class="tw:grid tw:gap-1.5 tw:px-3 tw:py-2.5" :aria-label="t('studyArea.observations.worklistTitle')">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.observations.worklistTitle') }}</h3>
      <QueryState :loading="worklist.isLoading.value" :error="worklist.error.value" compact @retry="worklist.refetch()">
        <template v-if="worklist.data.value">
          <p v-if="!worklist.data.value.configured" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observations.noWorklist') }}</p>
          <template v-else>
            <p data-testid="worklist-progress">{{ t('studyArea.observations.progress', { observed: worklist.data.value.observed, listed: worklist.data.value.listed, insufficient: worklist.data.value.insufficient }) }}</p>
            <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observations.required', { p: worklist.data.value.required_priorities.join(', ') }) }}</p>
            <v-btn-toggle v-model="filter" mandatory density="compact" class="tw:self-start">
              <v-btn value="missing" size="x-small">{{ t('studyArea.observations.showMissing') }}</v-btn>
              <v-btn value="all" size="x-small">{{ t('studyArea.observations.showAll') }}</v-btn>
            </v-btn-toggle>
            <ul class="tw:list-none tw:grid tw:gap-0.5 tw:ps-0">
              <li v-for="i in items" :key="i.building_id" class="tw:flex tw:items-baseline tw:gap-2">
                <span class="prio tw:text-2xs tw:font-semibold">{{ i.priority }}</span>
                <button type="button" class="tw:min-w-0 tw:truncate tw:text-start" @click="emit('focusBuilding', i.building_id)"><bdi dir="ltr" class="mono tw:text-2xs!">{{ i.building_id }}</bdi></button>
                <span class="tw:text-2xs tw:text-ink-3">{{ i.accepted.map((m) => t(`studyArea.observation.methods.${m}`)).join(' / ') }}</span>
                <span class="tw:ms-auto tw:text-2xs" :class="i.state === 'done' ? 'tw:text-ok' : i.state === 'insufficient' ? 'tw:text-warn' : 'tw:text-ink-3'">{{ t(`studyArea.observations.state.${i.state}`) }}</span>
              </li>
            </ul>
          </template>
        </template>
      </QueryState>
    </section>
  </div>
</template>

<style scoped>
.prio {
  min-inline-size: 1.6rem;
  color: rgb(var(--v-theme-ink-2));
}
</style>
