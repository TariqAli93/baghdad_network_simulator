<script setup lang="ts">
/**
 * Dataset, new-station template and resets (parity with the legacy workspace's settings column). The dataset change,
 * "apply to all" and the reset to the research baseline are computed by the backend from the core
 * (bns.app.design_actions) and applied as one undoable edit each; template values are plain fields of the
 * configuration, checked by the backend as they are typed. The synthetic-height share and the rule roofs are the
 * backend's (the dataset's quality report, the site rule).
 */
import { RotateCcw } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import { useStudioStore } from '@/features/studio/store'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()

const c = computed(() => studio.config)
const variants = computed(() => d.area.value?.variants ?? [])
const dataset = computed(() => design.validation.value?.dataset ?? null)
/** the propagation mechanisms of the configuration (read-only, from the backend) */
const mech = computed(() => (dataset.value?.mechanisms ?? {}) as { max_depth?: number; specular_reflection?: boolean; diffraction?: boolean; refraction?: boolean })
/** the values a new station takes (the backend's: the research baseline, then the experiment's own template) */
const tpl = computed(() => (design.validation.value?.template ?? {}) as Record<string, unknown>)

type Num = 'mast_height_m' | 'sectors' | 'azimuth_deg' | 'downtilt_deg' | 'tx_power_dbm' | 'hypothetical_height_m'
const fields: { key: Num; label: string; unit: string; step: number }[] = [
  { key: 'mast_height_m', label: 'station.mast', unit: 'm', step: 0.5 },
  { key: 'sectors', label: 'station.sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'station.bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'station.downtilt', unit: '°', step: 1 },
  { key: 'tx_power_dbm', label: 'station.power', unit: 'dBm', step: 1 },
]

/** a template number as shown (null: not set, e.g. no height for open ground yet) */
function value(key: Num): number | null {
  const v = tpl.value[key]
  return typeof v === 'number' ? v : null
}

function num(raw: unknown): number | null {
  if (raw === null || raw === '' || raw === undefined) return null
  const v = Number(raw)
  return Number.isFinite(v) ? v : null
}

/** one template value (a plain field of the configuration; the backend checks it) */
function setTemplate(key: Num | 'allow_hypothetical', raw: unknown): void {
  if (key === 'allow_hypothetical') {
    studio.edit((x) => (x.template = { ...tpl.value, ...x.template, allow_hypothetical: !!raw }))
    return
  }
  const v = num(raw)
  if (v === null && key !== 'hypothetical_height_m') return
  studio.edit((x) => (x.template = { ...tpl.value, ...x.template, [key]: key === 'sectors' && v !== null ? Math.round(v) : v }))
}

const templateIssues = computed(() => ({ errors: design.errors.value.filter((e) => (e.field ?? '').startsWith('template')), warnings: [] }))
</script>

<template>
  <div v-if="c" class="tw:grid tw:content-start tw:gap-4" data-testid="design-section">
    <section class="tw:grid tw:gap-2">
      <h3 class="tw:flex tw:items-center tw:gap-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.dataset.title') }}<span class="tag tag--trace">{{ t('studio.settings.trace') }}</span></h3>
      <v-select
        :model-value="c.variant"
        :items="variants"
        :label="t('studio.dataset.variant')"
        :disabled="actions.busy.value"
        :loading="actions.busy.value"
        dir="ltr"
        class="mono"
        data-testid="dataset-variant"
        @update:model-value="(v: string) => v !== c?.variant && actions.setVariant(v)"
      />
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.dataset.rebindNote') }}</p>
      <p v-if="dataset?.synthetic_percent != null" class="tw:rounded-control tw:bg-surface-variant tw:p-2 tw:text-2xs tw:text-ink-2" data-testid="synthetic-note">
        {{ t('studio.dataset.synthetic', { pct: dataset.synthetic_percent.toFixed(0) }) }}
      </p>
      <p v-if="actions.note.value" class="tw:text-2xs tw:text-warn" role="status" data-testid="design-note">{{ actions.note.value }}</p>
      <p v-if="actions.error.value" class="tw:text-2xs tw:text-bad" role="alert">{{ actions.error.value }}</p>
    </section>

    <section class="tw:grid tw:gap-2" data-testid="template-section">
      <h3 class="tw:flex tw:items-center tw:gap-2 tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.template.title') }}<span class="tag tag--trace">{{ t('studio.settings.trace') }}</span></h3>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.template.note') }}</p>
      <div class="tw:grid tw:grid-cols-2 tw:gap-2">
        <v-text-field
          v-for="f in fields"
          :key="f.key"
          type="number"
          :label="t(`studio.${f.label}`)"
          :suffix="f.unit"
          :step="f.step"
          :model-value="value(f.key)"
          :data-testid="`template-${f.key}`"
          dir="ltr"
          @update:model-value="(v) => setTemplate(f.key, v)"
        />
      </div>
      <v-switch :model-value="!!tpl.allow_hypothetical" :label="t('studio.template.allowHypothetical')" data-testid="template-allow" @update:model-value="(v) => setTemplate('allow_hypothetical', v)" />
      <v-text-field
        v-if="tpl.allow_hypothetical"
        type="number"
        :label="t('studio.station.hypHeight')"
        suffix="m"
        :step="1"
        :model-value="value('hypothetical_height_m')"
        :placeholder="t('studio.template.hypPlaceholder')"
        dir="ltr"
        data-testid="template-hypothetical_height_m"
        @update:model-value="(v) => setTemplate('hypothetical_height_m', v)"
      />
      <IssueList v-bind="templateIssues" />
      <v-btn variant="outlined" :disabled="!studio.stations.length || actions.busy.value" :loading="actions.busy.value" data-testid="template-apply-all" @click="actions.applyToAll()">
        {{ t('studio.template.applyAll') }}
      </v-btn>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.template.applyAllNote') }}</p>
    </section>

    <section v-if="dataset" class="tw:grid tw:gap-1 tw:text-2xs tw:text-ink-2" data-testid="mechanisms">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.mechanisms.title') }}</h3>
      <p>
        {{
          t('studio.mechanisms.line', {
            depth: mech.max_depth ?? '—',
            reflection: mech.specular_reflection ? t('studio.mechanisms.yes') : t('studio.mechanisms.no'),
            diffraction: mech.diffraction ? t('studio.mechanisms.yes') : t('studio.mechanisms.no'),
            refraction: mech.refraction ? t('studio.mechanisms.yes') : t('studio.mechanisms.no'),
          })
        }}
      </p>
      <p>
        {{
          t('studio.mechanisms.siteRule', {
            height: dataset.site_rule.min_roof_height_m ?? '—',
            area: dataset.site_rule.min_roof_area_m2 ?? '—',
            spacing: dataset.site_rule.min_spacing_m ?? '—',
            position: dataset.site_rule.antenna_position ?? '—',
          })
        }}
      </p>
      <p class="tw:text-ink-3">{{ t('studio.mechanisms.readOnly') }}</p>
    </section>

    <section class="tw:grid tw:gap-2">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studio.reset.title') }}</h3>
      <v-btn variant="outlined" :prepend-icon="RotateCcw" :disabled="actions.busy.value" data-testid="reset-baseline" @click="actions.resetBaseline()">{{ t('studio.reset.baseline') }}</v-btn>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.reset.baselineNote') }}</p>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studio.reset.undoNote') }}</p>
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
.tag--trace {
  color: rgb(var(--v-theme-warning));
  background: rgb(var(--v-theme-warning) / 0.12);
}
</style>
