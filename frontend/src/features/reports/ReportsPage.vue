<script setup lang="ts">
/**
 * Reports & Export (screen 7) in Atlas: a Folio. The toolbar chooses the run and the view; the index holds the
 * contents of the rendered report and the sections every report holds; the page shows one of three views — the
 * printable report of the run read as an Atlas document (ReportPreview: the backend's report, content unchanged), the
 * exports (ExportPanel: report file, ZIP, CSV/JSON, GeoJSON, GeoTIFF, figures, recorded files) or the parameters with
 * their sources (ParametersSection, P17); the aside says what the report is — classification first, the run's facts,
 * the scientific limitations as the report states them (RunSummary).
 */
import { ExternalLink } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRun } from '@/api/generated/runs/runs'
import { classKind } from '@/components/classification'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Folio from '@/components/Folio.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useProjectRuns } from '@/features/projects/scope'
import { reportableRuns } from '@/features/analysis/runs'
import ExportPanel from '@/features/reports/ExportPanel.vue'
import { scrollParent, useFolioWidths } from '@/features/reports/layout'
import { reportUrl, type ReportOutline } from '@/features/reports/outline'
import ParametersSection from '@/features/reports/ParametersSection.vue'
import ReportContents from '@/features/reports/ReportContents.vue'
import ReportPreview from '@/features/reports/ReportPreview.vue'
import RunSummary from '@/features/reports/RunSummary.vue'
import { reportRunOption } from '@/features/reports/runText'
import { errorMessage, stamp } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const active = useScreenActive()
const widths = useFolioWidths()

const runs = useProjectRuns()
const list = computed(() => reportableRuns(runs.data.value))
const runId = ref<string | null>(null)
watch(
  list,
  (l) => {
    if (l.length && !l.some((r) => r.run_id === runId.value)) runId.value = l[0]!.run_id
  },
  { immediate: true },
)
const item = computed(() => list.value.find((r) => r.run_id === runId.value) ?? null)
const run = useGetRun(computed(() => runId.value ?? ''), { query: { enabled: computed(() => !!runId.value), staleTime: Infinity, gcTime: 30 * 60_000 } })
const options = computed(() => list.value.map((r) => reportRunOption(r, t)))
const kind = computed(() => classKind(item.value?.classification.result))
const gba = computed(() => (item.value?.variant ?? '').toLowerCase().includes('gba'))
const notFit = computed(() => run.data.value?.area.fit_for_research === false)
const listError = computed(() => (runs.error.value ? errorMessage(runs.error.value, t('common.offline')) : null))

// ------------------------------------------------------------------ the report's language and the views
const lang = ref<'ar' | 'en'>(ui.lang)
const url = computed(() => (runId.value ? reportUrl(runId.value, lang.value) : null))
const LANGS = [
  { value: 'ar' as const, label: 'العربية' },
  { value: 'en' as const, label: 'English' },
]
type View = 'preview' | 'export' | 'parameters'
const view = ref<View>('preview')
const views = computed(() => [
  { value: 'preview' as const, label: t('reports.preview.title') },
  { value: 'export' as const, label: t('reports.export.title') },
  { value: 'parameters' as const, label: t('reports.params.title') },
])

// each view keeps its own place on the page
const pageEl = ref<HTMLElement | null>(null)
const scrollTops: Partial<Record<View, number>> = {}
watch(view, (now, before) => {
  const scroller = scrollParent(pageEl.value)
  if (!scroller) return
  scrollTops[before] = scroller.scrollTop
  void nextTick(() => (scroller.scrollTop = scrollTops[now] ?? 0))
})

// ------------------------------------------------------------------ the rendered report: outline, section in view
const preview = ref<InstanceType<typeof ReportPreview> | null>(null)
const outline = ref<ReportOutline | null>(null)
const section = ref(-1)
const previewState = ref<'loading' | 'ready' | 'error'>('loading')
watch(url, () => {
  outline.value = null
  section.value = -1
})
function goTo(index: number): void {
  if (view.value !== 'preview') view.value = 'preview'
  void nextTick(() => preview.value?.goTo(index))
}

function openPrintable(): void {
  if (url.value) window.open(url.value, '_blank', 'noopener')
}
provideCommands(() => (url.value ? [{ id: 'reports-open', label: t('reports.export.open'), icon: ExternalLink, run: openPrintable }] : []))
</script>

<template>
  <div class="rp-root">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="rp-toolbar">
        <ToolbarSelect v-if="list.length" v-model="runId" :options="options" :label="t('reports.run')" max-width="22rem" />
        <Segmented v-if="list.length" v-model="view" :options="views" :label="t('reports.view')" size="sm" testid="reports-view" class="rp-views" />
      </div>
    </Teleport>

    <Folio v-if="listError" testid="reports">
      <StateBlock kind="error" :title="t('reports.loadFailedTitle')" :text="listError">
        <v-btn size="small" variant="outlined" @click="runs.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
    </Folio>
    <Folio v-else-if="runs.isPending.value" testid="reports">
      <StateBlock kind="loading" :title="t('reports.loadingRuns')" />
    </Folio>
    <Folio v-else-if="!list.length || !item || !url || !runId" testid="reports">
      <StateBlock kind="empty" :title="t('reports.noRunsTitle')" :text="t('reports.noRuns')">
        <v-btn size="small" variant="outlined" to="/studio" data-testid="reports-to-studio">{{ t('reports.toStudio') }}</v-btn>
      </StateBlock>
    </Folio>

    <Folio v-else :index="widths.index" :aside="widths.aside" :kicker="t('reports.page.kicker')" :measure="1120" testid="reports">
      <template #index>
        <ReportContents :outline="outline" :active="view === 'preview' ? section : -1" :loading="previewState === 'loading'" @go="goTo" />
      </template>

      <template #head>
        <h2 class="rp-title"><bdi dir="ltr">{{ stamp(item.created_utc) }} UTC</bdi></h2>
        <p class="rp-desc"><bdi dir="ltr">{{ item.kind }} · {{ item.profile ?? '—' }} · {{ item.backend.toUpperCase() }}</bdi> — <bdi dir="ltr">{{ item.area }} / {{ item.variant }}</bdi></p>
      </template>
      <template #meta>
        <ClassificationBadge :result="item.classification.result" :label="item.classification.label" />
        <span v-if="item.invalid" class="at-tag at-tag--bad">{{ t('reports.invalidated') }}</span>
        <span v-if="gba" class="at-tag at-tag--warn">GlobalBuildingAtlas · CC BY-NC 4.0</span>
        <bdi dir="ltr" class="rp-id" :title="item.run_id" data-testid="report-run-id">{{ item.run_id }}</bdi>
      </template>
      <template #actions>
        <Segmented v-if="view !== 'parameters'" v-model="lang" :options="LANGS" :label="t('reports.language')" size="sm" testid="report-language" />
        <v-btn color="primary" :prepend-icon="ExternalLink" data-testid="report-open" @click="openPrintable">{{ t('reports.export.open') }}</v-btn>
      </template>

      <div ref="pageEl">
        <ReportPreview v-show="view === 'preview'" ref="preview" :url="url" :kind="kind" @outline="outline = $event" @active="section = $event" @state="previewState = $event" />
        <ExportPanel v-show="view === 'export'" :run-id="runId" :lang="lang" />
        <ParametersSection v-if="view === 'parameters'" />
      </div>

      <template #aside>
        <RunSummary :item="item" :gba="gba" :not-fit="notFit" :outline="outline" :loading="previewState === 'loading'" />
      </template>
    </Folio>
  </div>
</template>

<style scoped>
.rp-root {
  block-size: 100%;
}
.rp-toolbar {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-inline-size: 0;
}
.rp-views {
  flex: none;
}
.rp-title {
  font-size: 1.25rem;
  line-height: 1.3;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.rp-id {
  min-inline-size: 0;
  max-inline-size: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
  user-select: all;
}
.rp-desc {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
  overflow-wrap: anywhere;
}
</style>
