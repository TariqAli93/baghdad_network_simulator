<script setup lang="ts">
/**
 * 6G Roadmap (screen 6) in Atlas: a Folio. The index holds the four stages of configs/roadmap.yaml as a vertical
 * timeline (with what qualifies every stage: no date is a deployment date; candidate 6G bands are research
 * assumptions of the WRC-27 studies); the page is the selected stage to read — verified evidence with its registry
 * sources, provisional results filled from saved records, open questions (StageDocument); the aside holds the
 * student's own recommendation (StudentNotes, edited and saved) and the 5G site-reuse indicator (SiteReuse, recorded
 * runs only). The toolbar chooses the evidence run of the band comparison and the capacity trade-off. Nothing here is
 * generated as a conclusion.
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRoadmap } from '@/api/generated/catalog/catalog'
import { useListRuns } from '@/api/generated/runs/runs'
import Folio from '@/components/Folio.vue'
import StateBlock from '@/components/StateBlock.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { useScreenActive } from '@/composables/screen'
import { defaultBandRun, networkRuns } from '@/features/analysis/runs'
import { scrollParent, useFolioWidths } from '@/features/reports/layout'
import { evidenceRunOption } from '@/features/reports/runText'
import SiteReuse from '@/features/roadmap/SiteReuse.vue'
import StageDocument from '@/features/roadmap/StageDocument.vue'
import StageIndex from '@/features/roadmap/StageIndex.vue'
import StudentNotes from '@/features/roadmap/StudentNotes.vue'
import { noteText, stageText } from '@/features/roadmap/text'
import { errorMessage } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const active = useScreenActive()
const widths = useFolioWidths()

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
const position = computed(() => stages.value.findIndex((s) => s.id === selected.value))
const stage = computed(() => stages.value[position.value] ?? null)
const title = computed(() => (stage.value ? stageText(stage.value.id, 'title', stage.value.title, ui.lang) : null))
const purpose = computed(() => (stage.value ? stageText(stage.value.id, 'purpose', stage.value.purpose, ui.lang) : null))

// the evidence run of the band comparison and the capacity trade-off (as the legacy page: a saved network run)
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
const runOptions = computed(() => list.value.map((r) => evidenceRunOption(r, t)))

const note = computed(() => (stage.value ? (roadmap.data.value?.student_notes[stage.value.id] ?? null) : null))
const recorded = computed(() => (roadmap.data.value ? noteText(roadmap.data.value.note, ui.lang) : null))
const errorText = computed(() => (roadmap.error.value ? errorMessage(roadmap.error.value, t('common.offline')) : null))
const PANEL = 'rm-stage-panel'

// a new stage starts at the top of the page
const page = ref<HTMLElement | null>(null)
watch(selected, () => {
  void nextTick(() => {
    const scroller = scrollParent(page.value)
    if (scroller) scroller.scrollTop = 0
  })
})
/** the pager at the end of a stage: show that stage, and keep the keyboard on its tab in the index */
function go(id: string): void {
  selected.value = id
  void nextTick(() => document.getElementById(`rm-tab-${id}`)?.focus({ preventScroll: true }))
}
</script>

<template>
  <div class="rm-root">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="rm-toolbar">
        <ToolbarSelect v-if="list.length" v-model="evidenceRun" :options="runOptions" :label="t('roadmap.evidenceRun')" max-width="24rem" />
      </div>
    </Teleport>

    <Folio v-if="errorText" testid="roadmap">
      <StateBlock kind="error" :title="t('roadmap.loadFailedTitle')" :text="errorText">
        <v-btn size="small" variant="outlined" @click="roadmap.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
    </Folio>
    <Folio v-else-if="roadmap.isPending.value" testid="roadmap">
      <StateBlock kind="loading" :title="t('roadmap.loading')" />
    </Folio>
    <Folio v-else-if="!stage" testid="roadmap">
      <StateBlock kind="empty" :title="t('roadmap.noStagesTitle')" :text="t('roadmap.noStages')" />
    </Folio>

    <Folio v-else :index="widths.index" :aside="widths.aside" :kicker="t('roadmap.stageOf', { n: position + 1, total: stages.length })" :measure="1040" testid="roadmap">
      <template #index>
        <StageIndex v-model="selected" :stages="stages" :panel="PANEL" :recorded="recorded" />
      </template>
      <template #head>
        <h2 class="rm-title" :lang="title?.lang">{{ title?.text }}</h2>
        <p class="rm-purpose" :lang="purpose?.lang">{{ purpose?.text }}</p>
      </template>

      <div ref="page">
        <StageDocument :stage="stage" :stages="stages" :evidence-run="evidenceRun" :panel="PANEL" :labelled-by="`rm-tab-${stage.id}`" @go="go" />
      </div>

      <template #aside>
        <StudentNotes :stage="stage.id" :note="note" :problem="roadmap.data.value?.notes_problem ?? null" />
        <SiteReuse :evidence-run="evidenceRun" />
      </template>
    </Folio>
  </div>
</template>

<style scoped>
.rm-root {
  block-size: 100%;
}
.rm-toolbar {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.rm-title {
  font-size: 1.25rem;
  line-height: 1.3;
  font-weight: 600;
  letter-spacing: 0;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
}
.rm-purpose {
  max-inline-size: 75ch;
  font-size: 0.875rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.rm-purpose:lang(ar) {
  line-height: 1.7;
}
</style>
