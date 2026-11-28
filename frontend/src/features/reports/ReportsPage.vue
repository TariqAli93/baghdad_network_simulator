<script setup lang="ts">
/**
 * Reports & Export (screen 7): the real printable report of a saved run (bns.reporting.report.build_html, served by
 * /runs/{id}/report and framed from the same origin), its classification and scientific limitations up front, and
 * the export formats. In the prototype only the printable HTML opens; the other formats arrive in phase 4.
 */
import {
  Archive,
  Braces,
  ExternalLink,
  FileDown,
  FileSpreadsheet,
  Globe,
  Grid3x3,
  Image,
  TriangleAlert,
} from '@lucide/vue'
import { computed, onActivated, onDeactivated, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRun, useListRuns } from '@/api/generated/runs/runs'
import { ApiError, request } from '@/api/http'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { classKind, reportableRuns, stamp } from '@/features/analysis/runs'
import { readOutline, reportUrl, scrollToSection, type ReportOutline } from '@/features/reports/outline'
import { useUiStore } from '@/stores/ui'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const ui = useUiStore()
const active = ref(true)
onMounted(() => (active.value = true))
onActivated(() => (active.value = true))
onDeactivated(() => (active.value = false))

const runs = useListRuns({ query: { staleTime: 15_000 } })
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
const options = computed(() =>
  list.value.map((r) => ({
    value: r.run_id,
    title: `${stamp(r.created_utc)} · ${r.kind} · ${r.profile ?? '—'}`,
    subtitle: [r.invalid ? t('reports.invalidated') : t(`classification.${classKind(r.classification.result)}`), r.variant ?? '—'].join(' · '),
    ltr: true,
  })),
)

// ------------------------------------------------------------------ report language and the framed preview
const lang = ref<'ar' | 'en'>(ui.lang)
const url = computed(() => (runId.value ? reportUrl(runId.value, lang.value) : null))
const frame = ref<HTMLIFrameElement | null>(null)
const state = ref<'loading' | 'ready' | 'error'>('loading')
const failure = ref<string | null>(null)
const outline = shallowRef<ReportOutline | null>(null)
const reloads = ref(0)
function reload(): void {
  state.value = 'loading'
  failure.value = null
  reloads.value++
}
watch(url, () => {
  state.value = 'loading'
  failure.value = null
  outline.value = null
})

async function onLoad(): Promise<void> {
  let doc: Document | null = null
  try {
    doc = frame.value?.contentDocument ?? null
  } catch {
    doc = null
  }
  if (doc && doc.contentType === 'text/html' && doc.querySelector('h1, h2')) {
    outline.value = readOutline(doc)
    state.value = 'ready'
    return
  }
  // refused (the backend's error pages may not be framed) or not a report: ask the API why
  state.value = 'error'
  try {
    if (url.value) await request<string>({ url: url.value, method: 'GET', responseType: 'text' })
    failure.value = t('reports.preview.unreadable')
  } catch (e) {
    failure.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
  }
}

function openPrintable(): void {
  if (url.value) window.open(url.value, '_blank', 'noopener')
}
function goTo(index: number): void {
  const doc = frame.value?.contentDocument
  if (doc) scrollToSection(doc, index)
}

// ------------------------------------------------------------------ informational section list and exports
const SECTIONS = ['configuration', 'provenance', 'radio', 'statistics', 'plans', 'validation', 'limitations'] as const
const EXPORTS = [
  { id: 'pdf', icon: FileDown },
  { id: 'csv', icon: FileSpreadsheet },
  { id: 'json', icon: Braces },
  { id: 'geojson', icon: Globe },
  { id: 'geotiff', icon: Grid3x3 },
  { id: 'figures', icon: Image },
  { id: 'zip', icon: Archive },
] as const
const gba = computed(() => (item.value?.variant ?? '').toLowerCase().includes('gba'))
const listError = computed(() => {
  const e = runs.error.value
  if (!e) return null
  return e instanceof ApiError && e.offline ? t('common.offline') : String((e as Error).message ?? e)
})

provideCommands(() => (active.value && url.value ? [{ id: 'reports-open', label: t('reports.export.open'), icon: ExternalLink, run: openPrintable }] : []))
</script>

<template>
  <div class="tw:h-full">
    <!-- v-if: a deactivated (kept-alive) screen must not leave its tools in the shared top bar -->
    <Teleport v-if="active" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <ToolbarSelect v-if="list.length" v-model="runId" :options="options" :label="t('reports.run')" max-width="24rem" mono />
        <v-btn-toggle v-model="lang" mandatory density="compact" class="tw:shrink-0" :aria-label="t('reports.language')">
          <v-btn value="ar" height="28" lang="ar" class="tw:text-xs" :title="`${t('reports.language')}: العربية`">العربية</v-btn>
          <v-btn value="en" height="28" lang="en" class="tw:text-xs" :title="`${t('reports.language')}: English`">English</v-btn>
        </v-btn-toggle>
        <div class="tw:flex-1" />
        <v-btn color="primary" :prepend-icon="ExternalLink" :disabled="!url" class="tw:shrink-0" @click="openPrintable">{{ t('reports.export.open') }}</v-btn>
      </div>
    </Teleport>

    <div v-if="listError" class="tw:flex tw:items-center tw:gap-3 tw:p-6 tw:text-xs" role="alert">
      <span class="tw:text-bad">{{ t('reports.loadFailed', { message: listError }) }}</span>
      <v-btn size="small" variant="outlined" @click="runs.refetch()">{{ t('common.retry') }}</v-btn>
    </div>
    <p v-else-if="runs.isPending.value" class="tw:p-6 tw:text-xs tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <p v-else-if="!list.length" class="tw:p-6 tw:text-xs tw:text-ink-3">{{ t('reports.noRuns') }}</p>

    <WorkspaceLayout v-else screen="reports" :end="false" :bottom="false">
      <template #start>
        <div class="tw:h-full tw:overflow-auto tw:text-xs">
          <!-- what this report is: classification first -->
          <section class="tw:grid tw:gap-2 tw:border-b tw:border-line tw:p-4" :aria-label="t('reports.classification')">
            <div v-if="item" class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
              <ClassificationBadge :result="item.classification.result" :label="item.classification.label" />
            </div>
            <p v-if="item" class="tw:font-medium tw:text-ink"><bdi dir="ltr" lang="en">{{ item.classification.label }}</bdi></p>
            <p v-if="item?.classification.details" class="tw:text-2xs tw:text-ink-3"><bdi dir="ltr" lang="en">{{ item.classification.details }}</bdi></p>
            <p v-if="item?.invalid" class="tw:flex tw:gap-1.5 tw:text-bad" role="alert">
              <TriangleAlert :size="14" class="tw:mt-px tw:shrink-0" aria-hidden="true" />
              <span>{{ t('reports.invalid') }} <bdi dir="ltr" lang="en">{{ item.invalid_reason }}</bdi></span>
            </p>
            <p v-if="item?.classification.deviations.length" class="tw:text-warn">
              {{ t('reports.deviations') }} <bdi dir="ltr" lang="en">{{ item.classification.deviations.join('; ') }}</bdi>
            </p>
            <p v-if="gba" class="tw:flex tw:gap-1.5 tw:text-warn">
              <TriangleAlert :size="14" class="tw:mt-px tw:shrink-0" aria-hidden="true" />{{ t('reports.gba') }}
            </p>
            <dl v-if="item" class="an-kv tw:mt-1">
              <dt>{{ t('reports.facts.kind') }}</dt>
              <dd><bdi dir="ltr" class="mono">{{ item.kind }}</bdi></dd>
              <dt>{{ t('reports.facts.dataset') }}</dt>
              <dd><bdi dir="ltr" class="mono">{{ item.area }} / {{ item.variant }}</bdi></dd>
              <dt>{{ t('reports.facts.profile') }}</dt>
              <dd><bdi dir="ltr">{{ item.profile ?? '—' }} · {{ item.backend.toUpperCase() }}</bdi></dd>
              <dt>{{ t('reports.facts.created') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ stamp(item.created_utc) }} UTC</bdi></dd>
              <template v-if="run.data.value?.area.fit_for_research === false">
                <dt>{{ t('reports.facts.research') }}</dt>
                <dd class="tw:text-ink-2">{{ t('reports.facts.notFit') }}</dd>
              </template>
            </dl>
          </section>

          <!-- scientific limitations, as the rendered report states them -->
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="rep-lim">
            <h2 id="rep-lim" class="an-sect">{{ t('reports.limitations.title') }}</h2>
            <p v-if="state === 'loading'" class="tw:px-4 tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
            <p v-else-if="!outline?.limitations.length" class="tw:px-4 tw:text-ink-3">{{ t('reports.limitations.none') }}</p>
            <ul v-else class="tw:list-none lim tw:grid tw:gap-1.5 tw:px-4" :lang="outline.lang" :dir="outline.lang === 'ar' ? 'rtl' : 'ltr'">
              <li v-for="(l, i) in outline.limitations" :key="i">{{ l }}</li>
            </ul>
            <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('reports.limitations.source') }}</p>
          </section>

          <!-- sections (informational in the prototype) -->
          <section class="tw:border-b tw:border-line tw:pb-3" aria-labelledby="rep-sections">
            <h2 id="rep-sections" class="an-sect">{{ t('reports.sections.title') }}</h2>
            <ul class="tw:list-none tw:grid tw:gap-0.5 tw:px-4">
              <li v-for="s in SECTIONS" :key="s">
                <label class="tw:flex tw:items-center tw:gap-2 tw:text-ink-2">
                  <input type="checkbox" checked disabled class="check" />
                  {{ t(`reports.sections.${s}`) }}
                </label>
              </li>
            </ul>
            <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('reports.sections.note') }}</p>
            <template v-if="outline?.sections.length">
              <h3 class="tw:px-4 tw:pt-3 tw:pb-1 tw:text-2xs tw:font-semibold tw:text-ink-3">{{ t('reports.sections.rendered') }}</h3>
              <ol class="tw:list-none tw:grid tw:px-3" :lang="outline.lang">
                <li v-for="s in outline.sections" :key="s.index">
                  <button type="button" class="outline-btn tw:w-full tw:truncate tw:rounded-control tw:px-1.5 tw:py-0.5 tw:text-start" :dir="s.lang === 'ar' ? 'rtl' : 'ltr'" :lang="s.lang" @click="goTo(s.index)">{{ s.title }}</button>
                </li>
              </ol>
            </template>
          </section>

          <!-- exports -->
          <section class="tw:pb-4" aria-labelledby="rep-export">
            <h2 id="rep-export" class="an-sect">{{ t('reports.export.title') }}</h2>
            <div class="tw:grid tw:gap-1 tw:px-4">
              <v-btn variant="outlined" class="exp" :prepend-icon="ExternalLink" :disabled="!url" @click="openPrintable">{{ t('reports.export.open') }}</v-btn>
              <v-tooltip v-for="e in EXPORTS" :key="e.id" :text="t('common.comingInPhase', { phase: 4 })" location="end">
                <template #activator="{ props: tip }">
                  <span v-bind="tip" class="tw:block"><v-btn variant="text" class="exp tw:w-full" :prepend-icon="e.icon" disabled>{{ t(`reports.export.${e.id}`) }}</v-btn></span>
                </template>
              </v-tooltip>
            </div>
            <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('reports.export.note') }}</p>
          </section>
        </div>
      </template>

      <!-- live preview of the real printable report -->
      <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col tw:bg-surface-sunken">
        <div class="tw:flex tw:h-9 tw:shrink-0 tw:items-center tw:gap-3 tw:border-b tw:border-line tw:bg-surface tw:px-3 tw:text-2xs tw:text-ink-3">
          <span class="tw:font-semibold tw:text-ink-2">{{ t('reports.preview.title') }}</span>
          <span>{{ lang === 'ar' ? 'العربية' : 'English' }}</span>
          <bdi dir="ltr" class="mono tw:min-w-0 tw:truncate" :title="runId ?? ''">{{ runId }}</bdi>
          <span class="tw:flex-1" />
          <span v-if="state === 'loading'" role="status">{{ t('reports.preview.loading') }}</span>
        </div>
        <div class="tw:relative tw:min-h-0 tw:flex-1">
          <iframe
            v-if="url"
            :key="`${url}#${reloads}`"
            ref="frame"
            :src="url"
            class="tw:absolute tw:inset-0 tw:h-full tw:w-full tw:border-0 tw:bg-white"
            :class="{ 'tw:invisible': state === 'error' }"
            sandbox="allow-same-origin"
            referrerpolicy="no-referrer"
            :title="t('reports.preview.frame')"
            @load="onLoad"
          />
          <div v-if="state === 'error'" class="tw:absolute tw:inset-0 tw:grid tw:place-content-center tw:gap-3 tw:p-8 tw:text-center tw:text-xs" role="alert">
            <p class="tw:text-bad">{{ t('reports.preview.failed', { message: failure ?? '…' }) }}</p>
            <div><v-btn size="small" variant="outlined" @click="reload">{{ t('common.retry') }}</v-btn></div>
          </div>
        </div>
      </div>
    </WorkspaceLayout>
  </div>
</template>

<style scoped>
.lim li {
  position: relative;
  padding-inline-start: 0.75rem;
  color: rgb(var(--v-theme-ink));
  line-height: 1.45;
}
.lim li::before {
  content: '';
  position: absolute;
  inset-inline-start: 0;
  inset-block-start: 0.5em;
  inline-size: 4px;
  block-size: 4px;
  border-radius: 1px;
  background: rgb(var(--v-theme-warning));
}
.check {
  accent-color: rgb(var(--v-theme-primary));
}
.outline-btn {
  color: rgb(var(--v-theme-ink-2));
}
.outline-btn:hover {
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-variant));
}
.exp {
  justify-content: flex-start;
  text-transform: none;
  letter-spacing: normal;
}
</style>
