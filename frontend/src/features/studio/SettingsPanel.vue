<script setup lang="ts">
/**
 * Radio values (instant: re-evaluated from the path-gain cache, nothing traced), resolution and backend, and the
 * receiver height (both enter the propagation jobs: they need ray tracing). Values are checked by the backend
 * against the core's ranges as they are typed (validation errors appear here and block Save and Simulate).
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import SourcePanel from '@/features/reports/SourcePanel.vue'
import { useDesign } from '@/features/studio/design'
import DesignSection from '@/features/studio/DesignSection.vue'
import IssueList from '@/features/studio/IssueList.vue'
import { useStudioStore, type RadioValues } from '@/features/studio/store'

const { t } = useI18n()
const studio = useStudioStore()
const design = useDesign()
const c = computed(() => studio.config)

type RadioKey = keyof RadioValues
const radio: { key: RadioKey; unit: string; step: number; min: number; max: number; slider?: boolean }[] = [
  { key: 'interference_activity', unit: '', step: 0.05, min: 0, max: 1, slider: true },
  { key: 'coverage_threshold', unit: 'dB', step: 1, min: -20, max: 40 },
  { key: 'noise_figure_db', unit: 'dB', step: 0.5, min: 0, max: 20 },
  { key: 'rain_rate_mm_h', unit: 'mm/h', step: 1, min: 0, max: 200 },
]
const labels: Record<RadioKey, string> = { interference_activity: 'load', coverage_threshold: 'threshold', noise_figure_db: 'noiseFigure', rain_rate_mm_h: 'rain' }

/** a typed number; an empty or unreadable field changes nothing (never 0). The backend checks the range. */
function num(raw: unknown): number | null {
  if (raw === null || raw === '' || raw === undefined) return null
  const v = Number(raw)
  return Number.isFinite(v) ? v : null
}

function setRadio(key: RadioKey, raw: unknown): void {
  const v = num(raw)
  if (v !== null) studio.edit((d) => (d.radio = { ...d.radio, [key]: v }))
}

function setTop(key: 'rx_height_m' | 'cell_size_m' | 'rays_per_site', raw: unknown): void {
  const v = num(raw)
  if (v !== null) studio.edit((d) => (d[key] = key === 'rays_per_site' ? Math.round(v) : v))
}

/** another profile: preview and standard take their own cell size and ray count (the workspace's on_profile_change) */
function setProfile(p: string): void {
  const values = design.validation.value?.profiles?.[p]
  studio.edit((d) => {
    d.profile = p
    if (values) {
      d.cell_size_m = values.cell_size_m
      d.rays_per_site = values.rays_per_site
    }
  })
}

const issuesOf = (prefix: string) => ({
  errors: design.errors.value.filter((e) => (e.field ?? '').startsWith(prefix)),
  warnings: design.warnings.value.filter((e) => (e.field ?? '').startsWith(prefix)),
})
const traces = computed(() => design.traces.value)
/** radio values with an entry in configs/radio_system.yaml (rain is an atmosphere sensitivity case, not one) */
const SOURCED = new Set(['interference_activity', 'coverage_threshold', 'noise_figure_db', 'rx_height_m'])
const sourceOf = ref<string | null>(null)
</script>

<template>
  <div v-if="c" class="tw:grid tw:content-start tw:gap-4 tw:p-3" data-testid="settings-panel">
    <DesignSection />
    <section class="tw:grid tw:gap-2">
      <h3 class="tw:flex tw:items-center tw:gap-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.settings.radio') }}<span class="tag tag--instant">{{ t('studio.settings.instant') }}</span></h3>
      <template v-for="r in radio" :key="r.key">
        <div v-if="r.slider">
          <div class="tw:mb-0.5 tw:flex tw:justify-between tw:text-2xs tw:text-ink-2">
            <label :for="`radio-${r.key}`">{{ t(`studio.settings.${labels[r.key]}`) }}</label>
            <span class="num">{{ c.radio[r.key]?.toFixed(2) }}</span>
          </div>
          <v-slider :id="`radio-${r.key}`" :model-value="c.radio[r.key]" :min="r.min" :max="r.max" :step="r.step" :aria-label="t(`studio.settings.${labels[r.key]}`)" data-testid="radio-load" @update:model-value="(v: number) => setRadio(r.key, v)" />
        </div>
        <v-text-field v-else type="number" :label="t(`studio.settings.${labels[r.key]}`)" :suffix="r.unit" :step="r.step" :model-value="c.radio[r.key]" :data-testid="`radio-${r.key}`" dir="ltr" @update:model-value="(v) => setRadio(r.key, v)" />
        <button v-if="SOURCED.has(r.key)" type="button" class="tw:justify-self-start tw:text-2xs tw:text-ink-3 tw:underline" :data-testid="`source-${r.key}`" @click="sourceOf = r.key">{{ t('studio.settings.source') }}</button>
      </template>
      <v-dialog :model-value="!!sourceOf" max-width="560" @update:model-value="(v) => !v && (sourceOf = null)">
        <v-card class="tw:border tw:border-line tw:p-3" data-testid="source-dialog">
          <SourcePanel v-if="sourceOf" entity="radio_system" :field="sourceOf" />
        </v-card>
      </v-dialog>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.settings.rainNote') }}</p>
      <IssueList v-bind="issuesOf('radio')" />
    </section>

    <section class="tw:grid tw:gap-2">
      <h3 class="tw:flex tw:items-center tw:gap-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.settings.resolution') }}<span class="tag tag--trace">{{ t('studio.settings.trace') }}</span></h3>
      <v-btn-toggle :model-value="c.profile" mandatory class="tw:w-full" :aria-label="t('studio.settings.profile')" @update:model-value="setProfile">
        <v-btn v-for="p in ['preview', 'standard', 'custom']" :key="p" :value="p" class="tw:flex-1" :data-testid="`profile-${p}`">{{ t(`studio.settings.profiles.${p}`) }}</v-btn>
      </v-btn-toggle>
      <p class="tw:text-2xs tw:text-ink-3">{{ t(`studio.settings.profileStatus.${c.profile === 'custom' ? 'custom' : c.profile}`) }}</p>
      <div v-if="c.profile === 'custom'" class="tw:grid tw:grid-cols-2 tw:gap-2">
        <v-text-field type="number" :label="t('studio.settings.cell')" suffix="m" :model-value="c.cell_size_m" dir="ltr" @update:model-value="(v) => setTop('cell_size_m', v)" />
        <v-text-field type="number" :label="t('studio.settings.rays')" :model-value="c.rays_per_site" dir="ltr" @update:model-value="(v) => setTop('rays_per_site', v)" />
      </div>
      <p v-else class="tw:flex tw:gap-3 tw:text-2xs tw:text-ink-2"><Qty :value="c.cell_size_m" unit="m" /><Qty :value="c.rays_per_site.toExponential(0)" /></p>
      <p v-if="design.validation.value?.profile" class="tw:text-2xs tw:text-ink-3">{{ t('studio.settings.cells', { n: design.validation.value.profile.outdoor_cells }) }}</p>
      <p v-if="traces?.expected_trace_seconds" class="tw:text-2xs tw:text-ink-3">{{ t('studio.settings.perTrace', { s: traces.expected_trace_seconds.toFixed(0), basis: traces.basis ?? '' }) }}</p>
      <p v-else-if="traces" class="tw:text-2xs tw:text-ink-3">{{ t('studio.settings.noTiming') }}</p>
      <div>
        <div class="tw:mb-1 tw:text-2xs tw:text-ink-2">{{ t('studio.settings.backend') }}</div>
        <v-btn-toggle :model-value="c.backend" mandatory class="tw:w-full" :aria-label="t('studio.settings.backend')" @update:model-value="(v: string) => studio.edit((d) => (d.backend = v))">
          <v-btn value="cpu" class="tw:flex-1">{{ t('studio.settings.backends.cpu') }}</v-btn>
          <v-btn value="gpu" class="tw:flex-1">{{ t('studio.settings.backends.gpu') }}</v-btn>
        </v-btn-toggle>
        <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studio.settings.backendNote') }}</p>
      </div>
      <IssueList v-bind="issuesOf('cell_size_m')" />
      <IssueList v-bind="issuesOf('rays_per_site')" />
      <IssueList :errors="design.errors.value.filter((e) => e.field === 'profile' || e.field === 'backend')" />
    </section>

    <section class="tw:grid tw:gap-2">
      <h3 class="tw:flex tw:items-center tw:gap-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.settings.receivers') }}<span class="tag tag--trace">{{ t('studio.settings.trace') }}</span></h3>
      <v-text-field type="number" :label="t('studio.settings.rxHeight')" suffix="m" :step="0.5" :model-value="c.rx_height_m" dir="ltr" data-testid="rx-height" @update:model-value="(v) => setTop('rx_height_m', v)" />
      <IssueList v-bind="issuesOf('rx_height_m')" />
    </section>
  </div>
</template>

<style scoped>
.tag {
  font-size: 0.65rem;
  font-weight: 500;
  padding: 0 0.35rem;
  border-radius: 3px;
}
.tag--instant {
  color: rgb(var(--v-theme-success));
  background: rgba(var(--v-theme-success), 0.12);
}
.tag--trace {
  color: rgb(var(--v-theme-warning));
  background: rgba(var(--v-theme-warning), 0.12);
}
</style>
