<script setup lang="ts">
/**
 * Analysis (screen 5) in Atlas: Comparison — the carriers of one run, the comparability check across runs, two runs
 * A/B with the core's difference layer, the recorded analyses — and Scientific validation. Content pages lay their
 * sheets on the limestone ground (Folio: the runs to choose from in the index, the page beside it); A/B is a sheet of
 * comparison facts beside a plate of three synchronised maps. Reads saved runs and validation records only; it never
 * edits stations or starts a simulation. `?runs=id1,id2` (the Projects screen) opens the across-runs view;
 * `?mode=ab&a=…&b=…` and `?run=…` are deep links.
 */
import { BookOpen, Columns2, FileImage, GitCompareArrows, Layers, ShieldCheck } from '@lucide/vue'
import { computed, onActivated, onDeactivated, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import type { RunListItem } from '@/api/generated/model'
import { useListRuns } from '@/api/generated/runs/runs'
import Folio from '@/components/Folio.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import { provideCommands } from '@/composables/commands'
import ComparisonAB from '@/features/analysis/ComparisonAB.vue'
import ComparisonGenerations from '@/features/analysis/ComparisonGenerations.vue'
import ComparisonRuns from '@/features/analysis/ComparisonRuns.vue'
import { runsFromQuery } from '@/features/analysis/compare'
import RecordedAnalyses from '@/features/analysis/RecordedAnalyses.vue'
import RunIndex from '@/features/analysis/RunIndex.vue'
import { defaultBandRun, networkRuns, reportableRuns } from '@/features/analysis/runs'
import { useAnalysisStore, type AnalysisTab, type ComparisonMode } from '@/features/analysis/store'
import ValidationTab from '@/features/analysis/ValidationTab.vue'
import { errorMessage, stamp } from '@/lib/format'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const store = useAnalysisStore()
const active = ref(true)
onMounted(() => (active.value = true))
onActivated(() => (active.value = true))
onDeactivated(() => (active.value = false))

const runs = useListRuns({ query: { staleTime: 15_000 } })
const list = computed(() => networkRuns(runs.data.value))
/** every valid saved run (network runs, site plans, single-site runs), newest first: the across-runs choice */
const allRuns = computed(() => reportableRuns(runs.data.value).filter((r) => !r.invalid))

// ------------------------------------------------------------------ route ↔ selection (deep links: ?mode=ab&a=…&b=…, ?run=…)
const str = (v: unknown) => (typeof v === 'string' && v ? v : null)
watch(
  () => [route.name, route.params.tab, route.query] as const,
  () => {
    if (route.name !== 'analysis') return
    const tab = route.params.tab
    if (tab === 'comparison' || tab === 'validation') store.tab = tab
    const m = route.query.mode
    if (m === 'ab' || m === 'single' || m === 'runs' || m === 'recorded') store.mode = m
    const ids = runsFromQuery(route.query.runs)
    if (ids.length) {
      store.runIds = ids
      store.mode = 'runs'
      store.tab = 'comparison'
    }
    store.runId = str(route.query.run) ?? store.runId
    store.runA = str(route.query.a) ?? store.runA
    store.runB = str(route.query.b) ?? store.runB
  },
  { immediate: true },
)

function go(tab: AnalysisTab, mode: ComparisonMode): void {
  store.tab = tab
  store.mode = mode
  const query: Record<string, string> = tab === 'comparison' && mode !== 'single' ? { mode } : {}
  if (tab === 'comparison' && mode === 'runs' && store.runIds.length) query.runs = store.runIds.join(',')
  void router.replace({ name: 'analysis', params: { tab }, query })
}

/** a B run like A: same area and profile and at least one common carrier, else the next newest */
function partner(l: RunListItem[], aId: string | null): string | undefined {
  const runA = l.find((r) => r.run_id === aId)
  const others = l.filter((r) => r.run_id !== aId)
  const like = others.find((r) => runA && r.area === runA.area && r.profile === runA.profile && r.carriers.some((c) => runA.carriers.some((x) => x.id === c.id)))
  return (like ?? others[0] ?? l[0])?.run_id
}
watch(
  list,
  (l) => {
    if (!l.length) return
    const has = (id: string | null) => !!id && l.some((r) => r.run_id === id)
    if (!has(store.runId)) store.runId = defaultBandRun(l)!.run_id
    if (!has(store.runA)) store.runA = defaultBandRun(l)!.run_id
    if (!has(store.runB)) store.runB = partner(l, store.runA) ?? null
  },
  { immediate: true },
)

function setRunIds(ids: string[]): void {
  store.runIds = ids
  if (store.tab === 'comparison' && store.mode === 'runs') go('comparison', 'runs')
}
function toggleRun(id: string, on: boolean): void {
  const rest = store.runIds.filter((x) => x !== id)
  setRunIds(on ? [...rest, id] : rest)
}
function openAb(a: string, b: string): void {
  store.runA = a
  store.runB = b
  go('comparison', 'ab')
}

const tabOptions = computed(() => [
  { value: 'comparison' as AnalysisTab, label: t('analysis.tabs.comparison') },
  { value: 'validation' as AnalysisTab, label: t('analysis.tabs.validation') },
])
const modeOptions = computed(() => [
  { value: 'single' as ComparisonMode, label: t('analysis.mode.singleShort'), title: t('analysis.mode.single') },
  { value: 'runs' as ComparisonMode, label: t('analysis.mode.runsShort'), title: t('analysis.mode.runs') },
  { value: 'ab' as ComparisonMode, label: t('analysis.mode.abShort'), title: t('analysis.mode.ab'), ltr: true },
  { value: 'recorded' as ComparisonMode, label: t('analysis.mode.recordedShort'), title: t('analysis.mode.recorded') },
])
const listError = computed(() => (runs.error.value ? errorMessage(runs.error.value, t('common.offline')) : null))
const single = computed(() => list.value.find((r) => r.run_id === store.runId) ?? null)
const chosenRuns = computed(() => store.runIds.filter((id) => allRuns.value.some((r) => r.run_id === id)))
/** the comparison needs saved runs; the recorded analyses do not */
const needsRuns = computed(() => store.mode !== 'recorded')
const hasRuns = computed(() => (store.mode === 'runs' ? allRuns.value.length > 0 : list.value.length > 0))

provideCommands(() =>
  active.value
    ? [
        { id: 'analysis-generations', label: `${t('analysis.tabs.comparison')}: ${t('analysis.mode.single')}`, icon: Layers, run: () => go('comparison', 'single') },
        { id: 'analysis-runs', label: `${t('analysis.tabs.comparison')}: ${t('analysis.mode.runs')}`, icon: GitCompareArrows, run: () => go('comparison', 'runs') },
        { id: 'analysis-ab', label: `${t('analysis.tabs.comparison')}: ${t('analysis.mode.ab')}`, icon: Columns2, run: () => go('comparison', 'ab') },
        { id: 'analysis-recorded', label: `${t('analysis.tabs.comparison')}: ${t('analysis.mode.recorded')}`, icon: BookOpen, run: () => go('comparison', 'recorded') },
        { id: 'analysis-validation', label: t('analysis.tabs.validation'), icon: ShieldCheck, run: () => go('validation', store.mode) },
      ]
    : [],
)
</script>

<template>
  <div class="an">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="an-tb">
        <Segmented :model-value="store.tab" :options="tabOptions" :label="t('analysis.tabs.label')" testid="analysis-tab" @update:model-value="(v) => go(v, store.mode)" />
        <template v-if="store.tab === 'comparison'">
          <span class="an-tb__sep" aria-hidden="true" />
          <Segmented :model-value="store.mode" :options="modeOptions" :label="t('analysis.mode.label')" size="sm" testid="analysis-mode" @update:model-value="(v) => go('comparison', v)" />
        </template>
      </div>
    </Teleport>

    <ValidationTab v-if="store.tab === 'validation'" />
    <RecordedAnalyses v-else-if="store.mode === 'recorded'" />

    <div v-else-if="needsRuns && (listError || runs.isPending.value || !hasRuns)" class="an__ground">
      <div class="an__state">
        <StateBlock v-if="listError" kind="error" :title="t('analysis.state.failed')" :text="listError">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="runs.refetch()">{{ t('common.retry') }}</button>
        </StateBlock>
        <StateBlock v-else-if="runs.isPending.value" kind="loading" :title="t('analysis.state.loading')" />
        <StateBlock v-else kind="empty" :title="t('analysis.state.noRuns')" :text="t('analysis.noRuns')" data-testid="analysis-empty">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="router.push('/studio')">{{ t('analysis.state.toStudio') }}</button>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" @click="go('comparison', 'recorded')">{{ t('analysis.mode.recorded') }}</button>
        </StateBlock>
      </div>
    </div>

    <ComparisonAB v-else-if="store.mode === 'ab'" :run-a="store.runA ?? ''" :run-b="store.runB ?? ''" :runs="list" />

    <Folio
      v-else-if="store.mode === 'single'"
      :kicker="t('analysis.single.kicker')"
      :title="single ? `${stamp(single.created_utc)} · ${single.profile ?? '—'}` : t('analysis.single.none')"
      :description="single ? t('analysis.single.description', { n: single.carriers.length }) : null"
      :index="272"
      :measure="1440"
      testid="analysis-single"
    >
      <template #index>
        <RunIndex :runs="list" mode="one" :selected="store.runId ? [store.runId] : []" :title="t('analysis.index.network')" testid="run-index" @choose="(id) => (store.runId = id)" />
      </template>
      <template v-if="single" #meta>
        <bdi dir="ltr" class="an__id" :title="single.run_id">{{ single.run_id }}</bdi>
      </template>
      <template v-if="single" #actions>
        <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('analysis.single.figuresHint')" aria-describedby="an-figures-hint" data-testid="analysis-figures" @click="router.push({ name: 'reports', query: { run: single.run_id } })">
          <FileImage :size="15" aria-hidden="true" />{{ t('analysis.single.figures') }}
        </button>
        <span id="an-figures-hint" class="tw:sr-only">{{ t('analysis.single.figuresHint') }}</span>
      </template>
      <ComparisonGenerations :run-id="store.runId ?? ''" />
    </Folio>

    <Folio
      v-else
      :kicker="t('analysis.runs.kicker')"
      :title="t('analysis.mode.runs')"
      :description="t('analysis.runs.description')"
      :index="300"
      :measure="1440"
      testid="analysis-runs"
    >
      <template #index>
        <RunIndex :runs="allRuns" mode="many" :selected="chosenRuns" :title="t('analysis.index.saved')" testid="runs-index" @toggle="toggleRun" />
      </template>
      <template #meta>
        <span>{{ t('analysis.runs.chosen', { n: chosenRuns.length }) }}</span>
        <button v-if="chosenRuns.length" type="button" class="at-link an__clear" @click="setRunIds([])">{{ t('analysis.runs.clear') }}</button>
      </template>
      <ComparisonRuns :runs="allRuns" @update:run-ids="setRunIds" @ab="openAb" />
    </Folio>
  </div>
</template>

<style scoped>
.an {
  block-size: 100%;
  min-block-size: 0;
  background: rgb(var(--v-theme-background));
}
.an-tb {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-inline-size: 0;
  overflow-x: auto;
}
.an-tb__sep {
  flex: none;
  inline-size: 1px;
  block-size: 20px;
  background: rgb(var(--v-theme-border-strong));
}
.an__ground {
  display: grid;
  place-items: start center;
  block-size: 100%;
  padding: 48px 24px;
}
.an__state {
  inline-size: min(560px, 100%);
  padding: 8px;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.an__id {
  overflow: hidden;
  max-inline-size: 48ch;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.an__clear {
  font-size: 0.75rem;
}
</style>
