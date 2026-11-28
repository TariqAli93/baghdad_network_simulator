<script setup lang="ts">
/**
 * MATLAB cross-check (category 3, prepared and not executed on this computer): export a case package of a TR 38.901
 * comparison (built by the server in a temporary folder, bns.validation.matlab_case.export_case, downloaded as a
 * ZIP), and import MATLAB's results (matlab_results.csv from run_case.m) to compare them with the Sionna values
 * (bns.validation.matlab_case.compare) and check B1. The comparison is recorded only when asked, never overwritten,
 * and marks nothing validated by itself: the scope of the source run is shown with it.
 */
import { Download, FileUp } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { MatlabCase, MatlabComparison, Tr38901Folder } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Qty from '@/components/Qty.vue'
import { compareMatlab, downloadMatlabCase } from '@/features/analysis/data'
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import { ghz, stamp } from '@/features/analysis/runs'

const props = defineProps<{ cases: MatlabCase[]; folders: Tr38901Folder[] }>()
const emit = defineEmits<{ recorded: [] }>()
const { t } = useI18n()

// ------------------------------------------------------------------ export
const folder = ref<string | null>(null)
watch(
  () => props.folders,
  (f) => {
    if (f.length && !f.some((x) => x.folder === folder.value)) folder.value = f[0]!.folder
  },
  { immediate: true },
)
const scenario = ref<'UMa' | 'UMi'>('UMa')
const perClass = ref(100)
const exporting = ref(false)
const exported = ref<string | null>(null)
const exportError = ref<string | null>(null)
async function exportCase(): Promise<void> {
  if (!folder.value) return
  exporting.value = true
  exportError.value = null
  try {
    exported.value = await downloadMatlabCase(folder.value, scenario.value, perClass.value)
  } catch (e) {
    exportError.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
  } finally {
    exporting.value = false
  }
}

// ------------------------------------------------------------------ import
const caseName = ref<string | null>(null)
watch(
  () => props.cases,
  (c) => {
    if (c.length && !c.some((x) => x.case === caseName.value)) caseName.value = c[0]!.case
  },
  { immediate: true },
)
const file = ref<File | null>(null)
const record = ref(false)
const comparing = ref(false)
const comparison = ref<MatlabComparison | null>(null)
const compareError = ref<string | null>(null)
const selectedCase = computed(() => props.cases.find((c) => c.case === caseName.value) ?? null)
function onFile(e: Event): void {
  file.value = (e.target as HTMLInputElement).files?.[0] ?? null
  comparison.value = null
}
async function compare(): Promise<void> {
  if (!caseName.value || !file.value) return
  comparing.value = true
  compareError.value = null
  try {
    comparison.value = await compareMatlab(caseName.value, file.value, record.value)
    if (comparison.value.recorded) emit('recorded')
  } catch (e) {
    comparison.value = null
    compareError.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
  } finally {
    comparing.value = false
  }
}
const receivers = (r: Record<string, unknown> | null) => (r ?? {}) as { count?: number; height_m?: number; antenna?: string; selection?: string }
const failing = computed(() => ((comparison.value?.b1.failing ?? []) as string[]).join(', '))
</script>

<template>
  <div class="tw:grid tw:gap-3 tw:text-xs" data-testid="matlab-cases">
    <!-- export -->
    <fieldset class="tw:mx-4 tw:grid tw:gap-2 tw:rounded-control tw:border tw:border-line tw:p-2.5">
      <legend class="tw:px-1 tw:font-semibold tw:text-ink-2">{{ t('analysis.validation.matlab.exportTitle') }}</legend>
      <p v-if="!folders.length" class="tw:text-ink-3">{{ t('analysis.validation.tr.none') }}</p>
      <template v-else>
        <v-select v-model="folder" :items="folders.map((f) => ({ value: f.folder, title: `${stamp(f.created_utc)} · ${f.folder}` }))" density="compact" hide-details :label="t('analysis.validation.tr.folder')" data-testid="matlab-export-folder" />
        <div class="tw:flex tw:items-center tw:gap-2">
          <v-btn-toggle v-model="scenario" mandatory density="compact" :aria-label="t('analysis.validation.tr.model')">
            <v-btn value="UMa" height="26" class="tw:text-xs">UMa</v-btn>
            <v-btn value="UMi" height="26" class="tw:text-xs">UMi</v-btn>
          </v-btn-toggle>
          <v-text-field v-model.number="perClass" type="number" :min="1" :max="1000" density="compact" hide-details :label="t('analysis.validation.matlab.perClass')" class="tw:max-w-[9rem]" />
          <v-btn size="small" variant="outlined" :prepend-icon="Download" :loading="exporting" :disabled="!folder" data-testid="matlab-export" @click="exportCase">{{ t('analysis.validation.matlab.export') }}</v-btn>
        </div>
        <p v-if="exported" class="tw:text-ok" role="status" data-testid="matlab-exported">{{ t('analysis.validation.matlab.exported', { name: exported }) }}</p>
        <p v-if="exportError" class="tw:text-bad" role="alert">{{ exportError }}</p>
        <p class="tw:text-2xs tw:text-ink-3">{{ t('analysis.validation.matlab.exportNote') }}</p>
      </template>
    </fieldset>

    <!-- prepared and compared cases -->
    <p v-if="!cases.length" class="tw:px-4 tw:text-ink-3">{{ t('analysis.validation.matlab.none') }}</p>
    <article v-for="c in cases" :key="c.folder" class="tw:mx-4 tw:grid tw:gap-2 tw:border-t tw:border-line tw:pt-2">
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <bdi dir="ltr" class="mono tw:font-medium">{{ c.case }}</bdi>
        <span class="an-tag" :class="c.status === 'compared' ? (c.meets_b1 ? 'an-tag--ok' : 'an-tag--bad') : 'an-tag--warn'">
          {{ c.status === 'compared' ? t('analysis.validation.categories.matlabCompared') : t('analysis.validation.categories.matlabPrepared') }}
        </span>
      </div>
      <dl class="an-kv">
        <dt>{{ t('analysis.validation.matlab.bands') }}</dt>
        <dd><Qty v-for="f in c.frequencies_hz" :key="f" class="tw:me-2" :value="ghz(f)" unit="GHz" /></dd>
        <dt>{{ t('analysis.validation.matlab.receivers') }}</dt>
        <dd>
          <span class="num">{{ receivers(c.receivers).count ?? '—' }}</span>
          · <Qty :value="receivers(c.receivers).height_m ?? null" unit="m" />
          · <bdi dir="ltr" lang="en">{{ receivers(c.receivers).antenna ?? '—' }}</bdi>
        </dd>
        <dt>{{ t('analysis.validation.matlab.source') }}</dt>
        <dd><bdi dir="ltr" class="mono tw:text-2xs">{{ c.source_run ?? '—' }}</bdi></dd>
        <dt>{{ t('analysis.validation.matlab.meets') }}</dt>
        <dd :class="c.meets_b1 == null ? 'tw:text-ink-3' : c.meets_b1 ? 'tw:text-ok' : 'tw:text-bad'">
          {{ c.meets_b1 == null ? t('analysis.validation.matlab.notEvaluated') : c.meets_b1 ? t('common.yes') : t('common.no') }}
        </dd>
      </dl>
      <p v-if="c.status !== 'compared'" class="tw:text-2xs tw:text-warn">{{ t('analysis.validation.matlab.noComparison') }}</p>
    </article>

    <!-- import -->
    <fieldset v-if="cases.length" class="tw:mx-4 tw:grid tw:gap-2 tw:rounded-control tw:border tw:border-line tw:p-2.5">
      <legend class="tw:px-1 tw:font-semibold tw:text-ink-2">{{ t('analysis.validation.matlab.importTitle') }}</legend>
      <v-select v-model="caseName" :items="cases.map((c) => c.case)" density="compact" hide-details :label="t('analysis.validation.matlab.case')" />
      <label class="tw:flex tw:items-center tw:gap-2">
        <FileUp :size="14" aria-hidden="true" />
        <input type="file" accept=".csv,text/csv" data-testid="matlab-file" :aria-label="t('analysis.validation.matlab.file')" @change="onFile" />
      </label>
      <label class="tw:flex tw:items-center tw:gap-2 tw:text-2xs">
        <input v-model="record" type="checkbox" :disabled="selectedCase?.status === 'compared'" data-testid="matlab-record" />
        {{ selectedCase?.status === 'compared' ? t('analysis.validation.matlab.recordedAlready') : t('analysis.validation.matlab.record') }}
      </label>
      <div><v-btn size="small" color="primary" variant="flat" :loading="comparing" :disabled="!file || !caseName" data-testid="matlab-compare" @click="compare">{{ t('analysis.validation.matlab.compare') }}</v-btn></div>
      <p v-if="compareError" class="tw:text-bad" role="alert" data-testid="matlab-compare-error">{{ compareError }}</p>
      <div v-if="comparison" class="tw:grid tw:gap-1.5" data-testid="matlab-comparison">
        <p :class="comparison.b1.passes ? 'tw:text-ok' : 'tw:text-warn'" data-testid="matlab-b1">
          {{ comparison.b1.passes ? t('analysis.validation.matlab.b1Met', { tol: comparison.b1.tolerance_db }) : t('analysis.validation.matlab.b1NotMet', { tol: comparison.b1.tolerance_db ?? '—', items: failing }) }}
        </p>
        <RecordedDoc :blocks="comparison.markdown" />
        <p class="tw:text-2xs tw:text-ink-2">
          {{ t('analysis.validation.matlab.scope') }} <bdi dir="ltr" class="mono">{{ comparison.scope_key || '—' }}</bdi>
          ({{ comparison.has_scope ? t('analysis.validation.matlab.scopeOf', { run: comparison.source_run ?? '—' }) : t('analysis.validation.matlab.noScope') }})
        </p>
        <p class="tw:text-2xs" :class="comparison.package_verified ? 'tw:text-ok' : 'tw:text-warn'" data-testid="matlab-package">
          {{ comparison.package_verified ? t('analysis.validation.matlab.packageVerified') : t('analysis.validation.matlab.packageUnverified') }}
        </p>
        <p class="tw:text-2xs" :class="comparison.recorded ? 'tw:text-ok' : 'tw:text-ink-3'">{{ comparison.recorded ? t('analysis.validation.matlab.wasRecorded') : t('analysis.validation.matlab.notRecorded') }}</p>
        <p class="tw:rounded-control tw:border tw:border-line tw:bg-surface-variant tw:px-2 tw:py-1.5 tw:text-2xs tw:text-ink-2" data-testid="matlab-statement">{{ t('analysis.validation.matlab.statement') }}</p>
      </div>
    </fieldset>
  </div>
</template>
