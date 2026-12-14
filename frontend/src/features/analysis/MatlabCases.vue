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
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import { compareMatlab, downloadMatlabCase } from '@/features/analysis/data'
import FormSelect from '@/features/analysis/FormSelect.vue'
import RecordedDoc from '@/features/analysis/RecordedDoc.vue'
import { errorMessage, ghz, stamp } from '@/lib/format'

const props = defineProps<{ cases: MatlabCase[]; folders: Tr38901Folder[] }>()
const emit = defineEmits<{ recorded: [] }>()
const { t } = useI18n()
/** the TR 38.901 section of the same tab (ValidationTab.vue, heading id val-tr): scroll to it and move focus there */
function goToTr(): void {
  const heading = document.getElementById('val-tr')
  heading?.scrollIntoView({ block: 'start' })
  heading?.focus({ preventScroll: true })
}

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
const perClassOk = computed(() => Number.isInteger(perClass.value) && perClass.value >= 1 && perClass.value <= 1000)
const exporting = ref(false)
const exported = ref<string | null>(null)
const exportError = ref<string | null>(null)
async function exportCase(): Promise<void> {
  if (!folder.value || !perClassOk.value) return
  exporting.value = true
  exportError.value = null
  try {
    exported.value = await downloadMatlabCase(folder.value, scenario.value, perClass.value)
  } catch (e) {
    exportError.value = errorMessage(e, t('common.offline'))
  } finally {
    exporting.value = false
  }
}
const folderOptions = computed(() => props.folders.map((f) => ({ value: f.folder, title: `${stamp(f.created_utc)} · ${f.folder}` })))
const scenarioOptions = [
  { value: 'UMa' as const, label: 'UMa', ltr: true },
  { value: 'UMi' as const, label: 'UMi', ltr: true },
]
const exportReason = computed(() => (!folder.value ? t('analysis.validation.matlab.needFolder') : perClassOk.value ? null : t('analysis.validation.matlab.perClassRange')))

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
const caseOptions = computed(() => props.cases.map((c) => ({ value: c.case, title: c.case })))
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
    compareError.value = errorMessage(e, t('common.offline'))
  } finally {
    comparing.value = false
  }
}
const compareReason = computed(() => (!caseName.value ? t('analysis.validation.matlab.needCase') : !file.value ? t('analysis.validation.matlab.needFile') : null))
const receivers = (r: Record<string, unknown> | null) => (r ?? {}) as { count?: number; height_m?: number; antenna?: string; selection?: string }
const failing = computed(() => ((comparison.value?.b1.failing ?? []) as string[]).join(', '))
function setPerClass(v: number | string): void {
  if (typeof v === 'number') perClass.value = v
}
</script>

<template>
  <div class="mc" data-testid="matlab-cases">
    <!-- export -->
    <section class="mc__block" :aria-label="t('analysis.validation.matlab.exportTitle')">
      <h4 class="mc__h">{{ t('analysis.validation.matlab.exportTitle') }}</h4>
      <StateBlock v-if="!folders.length" kind="blocked" :title="t('analysis.validation.tr.none')" :text="t('analysis.validation.matlab.needComparison')" compact>
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="matlab-go-tr" @click="goToTr">{{ t('analysis.validation.matlab.goTr') }}</button>
      </StateBlock>
      <template v-else>
        <FormSelect v-model="folder" :items="folderOptions" :label="t('analysis.validation.tr.folder')" testid="matlab-export-folder" />
        <div class="mc__row">
          <div class="mc__field">
            <span class="mc__label">{{ t('analysis.validation.tr.model') }}</span>
            <Segmented v-model="scenario" :options="scenarioOptions" :label="t('analysis.validation.tr.model')" size="sm" testid="matlab-scenario" />
          </div>
          <EngField :model-value="perClass" :label="t('analysis.validation.matlab.perClass')" integer :error="perClassOk ? null : t('analysis.validation.matlab.perClassRange')" testid="matlab-per-class" class="mc__per" @update:model-value="setPerClass" />
        </div>
        <ExplainedAction v-slot="{ disabled }" :reason="exportReason">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="disabled || exporting" :aria-busy="exporting" data-testid="matlab-export" @click="exportCase">
            <span v-if="exporting" class="mc__spin at-spin" aria-hidden="true" /><Download v-else :size="14" aria-hidden="true" />{{ t('analysis.validation.matlab.export') }}
          </button>
        </ExplainedAction>
        <p v-if="exported" class="mc__ok" role="status" data-testid="matlab-exported">{{ t('analysis.validation.matlab.exported', { name: exported }) }}</p>
        <p v-if="exportError" class="at-callout at-callout--bad" role="alert">{{ exportError }}</p>
        <p class="at-note">{{ t('analysis.validation.matlab.exportNote') }}</p>
      </template>
    </section>

    <!-- prepared and compared cases -->
    <section class="mc__block" :aria-label="t('analysis.validation.matlab.cases')">
      <h4 class="mc__h">{{ t('analysis.validation.matlab.cases') }}</h4>
      <p v-if="!cases.length" class="at-note">{{ t('analysis.validation.matlab.none') }}</p>
      <article v-for="c in cases" :key="c.folder" class="mc__case">
        <div class="mc__case-head">
          <bdi dir="ltr" class="mc__case-name">{{ c.case }}</bdi>
          <span class="at-tag" :class="c.status === 'compared' ? (c.meets_b1 ? 'at-tag--ok' : 'at-tag--bad') : 'at-tag--warn'">
            {{ c.status === 'compared' ? t('analysis.validation.categories.matlabCompared') : t('analysis.validation.categories.matlabPrepared') }}
          </span>
        </div>
        <dl class="at-rows mc__rows">
          <div><dt>{{ t('analysis.validation.matlab.bands') }}</dt><dd><bdi dir="ltr" class="num">{{ c.frequencies_hz.map((f) => `${ghz(f)} GHz`).join(' · ') }}</bdi></dd></div>
          <div>
            <dt>{{ t('analysis.validation.matlab.receivers') }}</dt>
            <dd><bdi dir="ltr" class="num">{{ receivers(c.receivers).count ?? '—' }} · {{ receivers(c.receivers).height_m ?? '—' }} m · {{ receivers(c.receivers).antenna ?? '—' }}</bdi></dd>
          </div>
          <div><dt>{{ t('analysis.validation.matlab.source') }}</dt><dd><bdi dir="ltr" class="mc__small">{{ c.source_run ?? '—' }}</bdi></dd></div>
          <div>
            <dt>{{ t('analysis.validation.matlab.meets') }}</dt>
            <dd :class="c.meets_b1 == null ? 'mc__quiet' : c.meets_b1 ? 'mc__ok' : 'mc__bad'">
              {{ c.meets_b1 == null ? t('analysis.validation.matlab.notEvaluated') : c.meets_b1 ? t('common.yes') : t('common.no') }}
            </dd>
          </div>
        </dl>
        <p v-if="c.status !== 'compared'" class="at-note at-note--warn">{{ t('analysis.validation.matlab.noComparison') }}</p>
      </article>
    </section>

    <!-- import -->
    <section v-if="cases.length" class="mc__block" :aria-label="t('analysis.validation.matlab.importTitle')">
      <h4 class="mc__h">{{ t('analysis.validation.matlab.importTitle') }}</h4>
      <FormSelect v-model="caseName" :items="caseOptions" :label="t('analysis.validation.matlab.case')" testid="matlab-case" />
      <label class="mc__file">
        <span class="mc__label"><FileUp :size="14" aria-hidden="true" /><bdi dir="ltr">{{ t('analysis.validation.matlab.file') }}</bdi></span>
        <input type="file" accept=".csv,text/csv" class="mc__input" data-testid="matlab-file" @change="onFile" />
      </label>
      <label class="mc__check">
        <input v-model="record" type="checkbox" :disabled="selectedCase?.status === 'compared'" data-testid="matlab-record" />
        <span>{{ selectedCase?.status === 'compared' ? t('analysis.validation.matlab.recordedAlready') : t('analysis.validation.matlab.record') }}</span>
      </label>
      <ExplainedAction v-slot="{ disabled }" :reason="compareReason">
        <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="disabled || comparing" :aria-busy="comparing" data-testid="matlab-compare" @click="compare">
          <span v-if="comparing" class="mc__spin mc__spin--on at-spin" aria-hidden="true" />{{ t('analysis.validation.matlab.compare') }}
        </button>
      </ExplainedAction>
      <p v-if="compareError" class="at-callout at-callout--bad" role="alert" data-testid="matlab-compare-error">{{ compareError }}</p>
      <div v-if="comparison" class="mc__result" data-testid="matlab-comparison" aria-live="polite">
        <p class="mc__b1" :class="comparison.b1.passes ? 'mc__b1--ok' : 'mc__b1--warn'" data-testid="matlab-b1">
          {{ comparison.b1.passes ? t('analysis.validation.matlab.b1Met', { tol: comparison.b1.tolerance_db }) : t('analysis.validation.matlab.b1NotMet', { tol: comparison.b1.tolerance_db ?? '—', items: failing }) }}
        </p>
        <RecordedDoc :blocks="comparison.markdown" />
        <p class="mc__line">
          {{ t('analysis.validation.matlab.scope') }} <bdi dir="ltr" class="mc__small">{{ comparison.scope_key || '—' }}</bdi>
          ({{ comparison.has_scope ? t('analysis.validation.matlab.scopeOf', { run: comparison.source_run ?? '—' }) : t('analysis.validation.matlab.noScope') }})
        </p>
        <p class="mc__line" :class="comparison.package_verified ? 'mc__ok' : 'mc__warn'" data-testid="matlab-package">
          {{ comparison.package_verified ? t('analysis.validation.matlab.packageVerified') : t('analysis.validation.matlab.packageUnverified') }}
        </p>
        <p class="mc__line" :class="comparison.recorded ? 'mc__ok' : 'mc__quiet'">{{ comparison.recorded ? t('analysis.validation.matlab.wasRecorded') : t('analysis.validation.matlab.notRecorded') }}</p>
        <p class="at-callout" data-testid="matlab-statement">{{ t('analysis.validation.matlab.statement') }}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.mc {
  display: grid;
  gap: 16px;
  font-size: 0.8125rem;
}
.mc__block {
  display: grid;
  gap: 8px;
  min-inline-size: 0;
}
.mc__block + .mc__block {
  padding-block-start: 14px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.mc__h {
  font-size: 0.8125rem;
  font-weight: 600;
}
.mc__row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
}
.mc__field {
  display: grid;
  gap: 4px;
}
.mc__label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.mc__per {
  inline-size: 9rem;
}
.mc__spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-ink-3), 0.35);
  border-block-start-color: rgb(var(--v-theme-ink));
}
.mc__spin--on {
  border-color: rgba(var(--v-theme-on-primary), 0.35);
  border-block-start-color: rgb(var(--v-theme-on-primary));
}
.mc__ok {
  color: rgb(var(--v-theme-success));
}
.mc__warn {
  color: rgb(var(--v-theme-warning));
}
.mc__bad {
  color: rgb(var(--v-theme-error));
}
.mc__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.mc__small {
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}
.mc__case {
  display: grid;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.mc__case-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
}
.mc__case-name {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.mc__rows > div {
  grid-template-columns: minmax(90px, 40%) minmax(0, 1fr);
}
.mc__file {
  display: grid;
  gap: 4px;
}
.mc__input {
  max-inline-size: 100%;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.mc__input::file-selector-button {
  margin-inline-end: 10px;
  padding: 5px 10px;
  border: 0;
  border-radius: 8px;
  font: inherit;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
  cursor: pointer;
}
.mc__check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-2));
}
.mc__check input {
  flex: none;
  inline-size: 15px;
  block-size: 15px;
  margin-block-start: 1px;
  accent-color: rgb(var(--v-theme-ink));
}
.mc__result {
  display: grid;
  gap: 8px;
  padding-block-start: 8px;
}
.mc__b1 {
  padding: 8px 10px;
  border-radius: 8px;
  font-weight: 600;
  line-height: 1.45;
}
.mc__b1--ok {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-success), 0.35);
}
.mc__b1--warn {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-warning), 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-warning));
}
.mc__line {
  font-size: 0.75rem;
  line-height: 1.45;
}
</style>
