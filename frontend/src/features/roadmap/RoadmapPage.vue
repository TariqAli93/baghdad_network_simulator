<script setup lang="ts">
/**
 * 6G Roadmap (screen 6): the four stages of configs/roadmap.yaml as a timeline that follows the reading direction,
 * and the selected stage's items — verified evidence (with registry sources), provisional results filled from saved
 * records, open questions — beside the student's own recommendation (read-only in the prototype). No date is a
 * confirmed deployment date; nothing here is generated as a conclusion.
 */
import { BadgeCheck, CircleHelp, FlaskConical, PencilLine, Recycle } from '@lucide/vue'
import { computed, nextTick, onActivated, onDeactivated, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRoadmap } from '@/api/generated/catalog/catalog'
import type { RoadmapItemKind } from '@/api/generated/model'
import { useListRuns } from '@/api/generated/runs/runs'
import { ApiError } from '@/api/http'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { classKind, defaultBandRun, networkRuns, stamp } from '@/features/analysis/runs'
import RoadmapResult from '@/features/roadmap/RoadmapResult.vue'
import { itemText, noteText, stageText } from '@/features/roadmap/text'
import { useUiStore } from '@/stores/ui'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const ui = useUiStore()
const active = ref(true)
onActivated(() => (active.value = true))
onDeactivated(() => (active.value = false))
const roadmap = useGetRoadmap({ query: { staleTime: 5 * 60_000 } })
const stages = computed(() => roadmap.data.value?.stages ?? [])
const selected = ref<string | null>(null)
watch(
  stages,
  (s) => {
    if (s.length && !s.some((x) => x.id === selected.value)) selected.value = s[0]!.id
  },
  { immediate: true },
)
const index = computed(() => stages.value.findIndex((s) => s.id === selected.value))
const stage = computed(() => stages.value[index.value] ?? null)

const KIND_ICON = { verified: BadgeCheck, result: FlaskConical, question: CircleHelp } as const
const count = (id: string, kind: RoadmapItemKind) => stages.value.find((s) => s.id === id)?.items.filter((i) => i.kind === kind).length ?? 0
const KINDS: RoadmapItemKind[] = ['verified', 'result', 'question']

// evidence run for the band comparison and the capacity trade-off (as the legacy page: a saved network run)
const runs = useListRuns({ query: { staleTime: 15_000 } })
const list = computed(() => networkRuns(runs.data.value))
const evidenceRun = ref<string | null>(null)
watch(
  list,
  (l) => {
    if (l.length && !l.some((r) => r.run_id === evidenceRun.value)) evidenceRun.value = defaultBandRun(l)!.run_id
  },
  { immediate: true },
)
const runOptions = computed(() =>
  list.value.map((r) => ({
    value: r.run_id,
    title: `${stamp(r.created_utc)} · ${r.profile ?? '—'}`,
    subtitle: [t(`classification.${classKind(r.classification.result)}`), r.variant ?? '—', t('analysis.carriersN', { n: r.carriers.length })].join(' · '),
    ltr: true,
  })),
)

const note = computed(() => (stage.value ? roadmap.data.value?.student_notes[stage.value.id] ?? null : null))
const recorded = computed(() => (roadmap.data.value ? noteText(roadmap.data.value.note, ui.lang) : null))
const errorText = computed(() => {
  const e = roadmap.error.value
  if (!e) return null
  return e instanceof ApiError && e.offline ? t('common.offline') : String((e as Error).message ?? e)
})

// stepper keyboard: arrows follow the reading direction
const steps = ref<HTMLButtonElement[]>([])
function onKey(e: KeyboardEvent, i: number): void {
  const rtl = document.documentElement.dir === 'rtl'
  const n = stages.value.length
  let next = -1
  if (e.key === (rtl ? 'ArrowLeft' : 'ArrowRight')) next = Math.min(n - 1, i + 1)
  else if (e.key === (rtl ? 'ArrowRight' : 'ArrowLeft')) next = Math.max(0, i - 1)
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = n - 1
  if (next < 0) return
  e.preventDefault()
  selected.value = stages.value[next]!.id
  void nextTick(() => steps.value[next]?.focus())
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <ToolbarSelect
          v-if="list.length"
          v-model="evidenceRun"
          :options="runOptions"
          :label="t('roadmap.evidenceRun')"
          max-width="22rem"
          mono
        />
      </div>
    </Teleport>

    <div v-if="errorText" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
      <span class="tw:text-bad">{{ t('roadmap.loadFailed', { message: errorText }) }}</span>
      <v-btn size="small" variant="outlined" @click="roadmap.refetch()">{{ t('common.retry') }}</v-btn>
    </div>
    <p v-else-if="roadmap.isPending.value" class="tw:p-6 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <p v-else-if="!stages.length" class="tw:p-6 tw:text-xs tw:text-ink-3">{{ t('roadmap.noStages') }}</p>

    <template v-else>
      <!-- timeline of the four stages (flows with the reading direction) -->
      <div class="tw:shrink-0 tw:border-b tw:border-line tw:bg-surface">
        <div class="stepper tw:grid tw:px-4 tw:pt-3" role="tablist" :aria-label="t('roadmap.stepper')" :style="{ gridTemplateColumns: `repeat(${stages.length}, minmax(0, 1fr))` }">
          <button
            v-for="(s, i) in stages"
            :key="s.id"
            ref="steps"
            type="button"
            role="tab"
            class="step"
            :class="{ 'step--on': s.id === selected, 'step--done': i < index }"
            :aria-selected="s.id === selected"
            :aria-controls="`stage-${s.id}`"
            :tabindex="s.id === selected ? 0 : -1"
            @click="selected = s.id"
            @keydown="onKey($event, i)"
          >
            <span class="step__n num" aria-hidden="true">{{ i + 1 }}</span>
            <span class="tw:grid tw:min-w-0 tw:gap-1 tw:text-start">
              <span class="tw:text-2xs tw:text-ink-3">{{ t('roadmap.stageN', { n: i + 1 }) }}</span>
              <span class="step__title" :lang="stageText(s.id, 'title', s.title, ui.lang).lang">{{ stageText(s.id, 'title', s.title, ui.lang).text }}</span>
              <span class="tw:flex tw:flex-wrap tw:gap-x-2.5 tw:gap-y-0.5 tw:text-2xs tw:text-ink-3">
                <span v-for="k in KINDS" :key="k" class="tw:inline-flex tw:items-center tw:gap-1" :class="`kind-${k}`" :title="t(`roadmap.kinds.${k}`)">
                  <component :is="KIND_ICON[k]" :size="12" aria-hidden="true" />{{ t(`roadmap.counts.${k}`, { n: count(s.id, k) }) }}
                </span>
              </span>
            </span>
          </button>
        </div>
        <p class="tw:flex tw:flex-wrap tw:gap-x-4 tw:gap-y-0.5 tw:border-t tw:border-line tw:px-4 tw:py-1.5 tw:text-2xs tw:text-ink-3">
          <span v-if="recorded" :lang="recorded.lang">{{ recorded.text }}</span>
          <span>{{ t('roadmap.candidateNote') }}</span>
        </p>
      </div>

      <!-- the selected stage -->
      <div v-if="stage" :id="`stage-${stage.id}`" class="tw:min-h-0 tw:flex-1 tw:overflow-auto" role="tabpanel" :aria-label="stageText(stage.id, 'title', stage.title, ui.lang).text">
        <div class="rm-grid">
          <section class="tw:min-w-0 tw:px-5 tw:pt-4 tw:pb-6" :aria-label="t('roadmap.itemsOf')">
            <header class="tw:mb-3 tw:grid tw:gap-0.5">
              <h2 class="tw:text-sm tw:font-semibold tw:text-ink" :lang="stageText(stage.id, 'title', stage.title, ui.lang).lang">{{ stageText(stage.id, 'title', stage.title, ui.lang).text }}</h2>
              <p class="tw:text-xs tw:text-ink-2" :lang="stageText(stage.id, 'purpose', stage.purpose, ui.lang).lang">{{ stageText(stage.id, 'purpose', stage.purpose, ui.lang).text }}</p>
            </header>
            <ol class="tw:m-0 tw:grid tw:list-none tw:gap-2 tw:p-0">
              <li v-for="(item, n) in stage.items" :key="n" class="item" :class="`item--${item.kind}`">
                <div class="tw:mb-1 tw:flex tw:flex-wrap tw:items-center tw:gap-x-3 tw:gap-y-1">
                  <span class="tw:inline-flex tw:items-center tw:gap-1.5 tw:text-2xs tw:font-semibold" :class="`kind-${item.kind}`" :title="t(`roadmap.kindHints.${item.kind}`)">
                    <component :is="KIND_ICON[item.kind]" :size="13" aria-hidden="true" />{{ t(`roadmap.kinds.${item.kind}`) }}
                  </span>
                  <span v-if="item.metric" class="tw:text-2xs tw:text-ink-3">{{ t('roadmap.metric') }}: {{ t(`roadmap.metrics.${item.metric}`) }}</span>
                  <span v-if="item.sources?.length" class="tw:ms-auto tw:inline-flex tw:flex-wrap tw:items-center tw:gap-1 tw:text-2xs tw:text-ink-3">
                    {{ t('roadmap.sources') }}
                    <bdi v-for="src in item.sources" :key="src" dir="ltr" class="an-tag mono" title="docs/references.md">{{ src }}</bdi>
                  </span>
                </div>
                <p
                  class="tw:text-xs tw:leading-relaxed tw:text-ink"
                  :lang="itemText(stage.id, n, item.text, ui.lang).lang"
                  :dir="itemText(stage.id, n, item.text, ui.lang).lang === 'en' ? 'ltr' : undefined"
                  :title="ui.lang === 'ar' && itemText(stage.id, n, item.text, ui.lang).lang === 'en' ? t('roadmap.recordedEnglish') : undefined"
                >
                  {{ itemText(stage.id, n, item.text, ui.lang).text }}
                </p>
                <RoadmapResult v-if="item.kind === 'result' && item.metric" :metric="item.metric" :run-id="evidenceRun ?? ''" />
              </li>
            </ol>
          </section>

          <aside class="rm-aside tw:min-w-0">
            <section class="tw:border-b tw:border-line tw:pb-4" aria-labelledby="rm-notes">
              <div class="tw:flex tw:items-center tw:justify-between tw:gap-2 tw:pe-3">
                <h2 id="rm-notes" class="an-sect">{{ t('roadmap.notes.title') }}</h2>
                <v-tooltip :text="t('common.comingInPhase', { phase: 4 })" location="bottom">
                  <template #activator="{ props: tip }">
                    <span v-bind="tip"><v-btn size="small" variant="text" disabled :prepend-icon="PencilLine">{{ t('roadmap.notes.edit') }}</v-btn></span>
                  </template>
                </v-tooltip>
              </div>
              <div class="tw:mx-4 tw:rounded-control tw:border tw:border-line tw:bg-surface-sunken tw:p-3 tw:text-xs">
                <p v-if="note?.text" class="tw:whitespace-pre-wrap tw:text-ink">{{ note.text }}</p>
                <p v-else class="tw:text-ink-3">{{ t('roadmap.notes.empty') }}</p>
              </div>
              <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">
                <template v-if="note?.saved_utc">{{ t('roadmap.notes.saved', { date: stamp(note.saved_utc) }) }} · </template>{{ t('roadmap.notes.readonly') }}
              </p>
            </section>

            <section class="tw:pb-4" aria-labelledby="rm-reuse">
              <h2 id="rm-reuse" class="an-sect tw:flex tw:items-center tw:gap-1.5"><Recycle :size="13" aria-hidden="true" />{{ t('roadmap.reuse.title') }}</h2>
              <div class="tw:mx-4 tw:grid tw:gap-2 tw:rounded-control tw:border tw:border-dashed tw:border-line-strong tw:p-3 tw:text-xs">
                <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
                  <span class="an-tag an-tag--warn">{{ t('roadmap.reuse.status') }}</span>
                  <span class="an-tag">{{ t('roadmap.reuse.gap') }}</span>
                </div>
                <p class="tw:leading-relaxed tw:text-ink-2">{{ t('roadmap.reuse.body') }}</p>
              </div>
            </section>
          </aside>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.step {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 0.625rem;
  padding-block: 0.25rem 0.75rem;
  padding-inline: 0 1rem;
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 -2px 0 transparent;
  text-align: start;
}
/* the timeline: a line from this stage's number to the next one, in reading order */
.step:not(:last-child)::after {
  content: '';
  position: absolute;
  inset-block-start: calc(0.25rem + 11px);
  inset-inline-start: 30px;
  inset-inline-end: 8px;
  border-block-start: 1px solid rgb(var(--v-theme-border-strong));
}
.step__n {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  inline-size: 22px;
  block-size: 22px;
  flex: none;
  border-radius: 50%;
  font-size: 0.6875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgb(var(--v-theme-border-strong));
}
.step__title {
  font-size: 0.8125rem;
  font-weight: 600;
  line-height: 1.25;
  color: rgb(var(--v-theme-ink-2));
}
.step:hover .step__title {
  color: rgb(var(--v-theme-ink));
}
.step--done .step__n {
  border-color: rgb(var(--v-theme-ink-3));
}
.step--on {
  box-shadow: inset 0 -2px 0 rgb(var(--v-theme-primary));
}
.step--on .step__n {
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
  border-color: rgb(var(--v-theme-primary));
}
.step--on .step__title {
  color: rgb(var(--v-theme-ink));
}
.step:focus-visible {
  outline-offset: -2px;
}

.kind-verified {
  color: rgb(var(--v-theme-success));
}
.kind-result {
  color: rgb(var(--v-theme-warning));
}
.kind-question {
  color: rgb(var(--v-theme-info));
}

.item {
  padding: 0.625rem 0.875rem;
  border: 1px solid rgb(var(--v-theme-border));
  border-inline-start-width: 3px;
  border-radius: 4px;
  background: rgb(var(--v-theme-surface));
}
.item--verified {
  border-inline-start-color: rgb(var(--v-theme-success));
}
.item--result {
  border-inline-start-color: rgb(var(--v-theme-warning));
}
.item--question {
  border-inline-start-style: dashed;
  border-inline-start-color: rgb(var(--v-theme-info));
  background: rgb(var(--v-theme-surface-sunken));
}

.rm-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
@media (min-width: 1200px) {
  .rm-grid {
    grid-template-columns: minmax(0, 1fr) 22rem;
    min-block-size: 100%;
  }
  .rm-aside {
    border-inline-start: 1px solid rgb(var(--v-theme-border));
    background: rgb(var(--v-theme-surface));
  }
}
</style>
