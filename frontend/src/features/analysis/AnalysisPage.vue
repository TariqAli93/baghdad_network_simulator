<script setup lang="ts">
/**
 * Analysis (screen 5): Comparison (carriers of one run; across runs with the comparability check; two runs A/B with a
 * difference layer; recorded analyses) and Scientific validation. Reads saved runs and validation records only; it
 * never edits stations or starts a simulation. `?runs=id1,id2` (the Projects screen) opens the across-runs view.
 */
import { BookOpen, Columns2, GitCompareArrows, Layers, ShieldCheck } from '@lucide/vue'
import { computed, onActivated, onDeactivated, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { useListRuns } from '@/api/generated/runs/runs'
import { ApiError } from '@/api/http'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { provideCommands } from '@/composables/commands'
import ComparisonAB from '@/features/analysis/ComparisonAB.vue'
import ComparisonGenerations from '@/features/analysis/ComparisonGenerations.vue'
import ComparisonRuns from '@/features/analysis/ComparisonRuns.vue'
import RecordedAnalyses from '@/features/analysis/RecordedAnalyses.vue'
import { runsFromQuery } from '@/features/analysis/compare'
import ScreenTabs from '@/features/analysis/ScreenTabs.vue'
import ValidationTab from '@/features/analysis/ValidationTab.vue'
import { classKind, defaultBandRun, networkRuns, reportableRuns, stamp } from '@/features/analysis/runs'
import { useAnalysisStore, type AnalysisTab, type ComparisonMode } from '@/features/analysis/store'
import type { RunListItem } from '@/api/generated/model'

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

const options = computed(() =>
  list.value.map((r) => ({
    value: r.run_id,
    title: `${stamp(r.created_utc)} · ${r.profile ?? '—'}`,
    subtitle: [t(`classification.${classKind(r.classification.result)}`), r.variant ?? '—', t('analysis.carriersN', { n: r.carriers.length }), t('analysis.stationsN', { n: r.stations })].join(' · '),
    ltr: true,
  })),
)

function setRunIds(ids: string[]): void {
  store.runIds = ids
  if (store.tab === 'comparison' && store.mode === 'runs') go('comparison', 'runs')
}
function openAb(a: string, b: string): void {
  store.runA = a
  store.runB = b
  go('comparison', 'ab')
}

const tabs = computed(() => [
  { value: 'comparison' as const, label: t('analysis.tabs.comparison') },
  { value: 'validation' as const, label: t('analysis.tabs.validation') },
])
const listError = computed(() => {
  const e = runs.error.value
  if (!e) return null
  return e instanceof ApiError && e.offline ? t('common.offline') : String((e as Error).message ?? e)
})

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
  <div class="tw:h-full">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <ScreenTabs :model-value="store.tab" :tabs="tabs" :label="t('analysis.tabs.label')" @update:model-value="(v) => go(v, store.mode)" />
        <template v-if="store.tab === 'comparison'">
          <v-divider vertical class="tw:my-2" />
          <v-btn-toggle :model-value="store.mode" mandatory class="tw:shrink-0" :aria-label="t('analysis.mode.label')" @update:model-value="(v: ComparisonMode) => go('comparison', v)">
            <v-btn value="single" height="28" class="tw:text-xs" :title="t('analysis.mode.single')"><Layers :size="14" class="tw:me-1.5" />{{ t('analysis.mode.singleShort') }}</v-btn>
            <v-btn value="runs" height="28" class="tw:text-xs" :title="t('analysis.mode.runs')" data-testid="mode-runs"><GitCompareArrows :size="14" class="tw:me-1.5" />{{ t('analysis.mode.runsShort') }}</v-btn>
            <v-btn value="ab" height="28" class="tw:text-xs" :title="t('analysis.mode.ab')" data-testid="mode-ab"><Columns2 :size="14" class="tw:me-1.5" />{{ t('analysis.mode.abShort') }}</v-btn>
            <v-btn value="recorded" height="28" class="tw:text-xs" :title="t('analysis.mode.recorded')" data-testid="mode-recorded"><BookOpen :size="14" class="tw:me-1.5" />{{ t('analysis.mode.recordedShort') }}</v-btn>
          </v-btn-toggle>
          <template v-if="list.length">
            <ToolbarSelect
              v-if="store.mode === 'single'"
              v-model="store.runId"
              :options="options"
              :label="t('analysis.run')"
              max-width="19rem"
              mono
            />
            <template v-else-if="store.mode === 'ab'">
              <ToolbarSelect v-model="store.runA" :options="options" :label="t('analysis.runA')" max-width="15rem" mono />
              <ToolbarSelect v-model="store.runB" :options="options" :label="t('analysis.runB')" max-width="15rem" mono />
            </template>
          </template>
        </template>
      </div>
    </Teleport>

    <div v-if="store.tab === 'validation'" class="tw:h-full"><ValidationTab /></div>
    <template v-else>
      <div v-if="listError" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
        <span class="tw:text-bad">{{ t('analysis.loadFailed', { message: listError }) }}</span>
        <v-btn size="small" variant="outlined" @click="runs.refetch()">{{ t('common.retry') }}</v-btn>
      </div>
      <p v-else-if="runs.isPending.value" class="tw:p-6 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
      <p v-else-if="!list.length" class="tw:p-6 tw:text-xs tw:text-ink-3">{{ t('analysis.noRuns') }}</p>
      <ComparisonGenerations v-else-if="store.mode === 'single'" :run-id="store.runId ?? ''" />
      <ComparisonRuns v-else-if="store.mode === 'runs'" :runs="allRuns" @update:run-ids="setRunIds" @ab="openAb" />
      <RecordedAnalyses v-else-if="store.mode === 'recorded'" />
      <ComparisonAB v-else :run-a="store.runA ?? ''" :run-b="store.runB ?? ''" />
    </template>
  </div>
</template>
