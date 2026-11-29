<script setup lang="ts">
/**
 * Stage 1, Area: the study area and the dataset the experiment is built on (another height variant is re-bound by the
 * core: bns.app.design_actions), the share of synthetic heights, the values a new station takes (the experiment's
 * template; "apply to all" through the core), the propagation mechanisms and the site rule (read-only, from the
 * configuration files) and the reset to the research baseline. Every number is the backend's; every change is one
 * undoable edit.
 */
import { ChevronDown, RotateCcw } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import EngField from '@/components/EngField.vue'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import { issueText } from '@/features/studio/issues'
import { useStudioStore } from '@/features/studio/store'

const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()

const dataset = computed(() => design.validation.value?.dataset ?? null)
const mech = computed(() => (dataset.value?.mechanisms ?? {}) as { max_depth?: number; specular_reflection?: boolean; diffraction?: boolean; refraction?: boolean })
const buildings = computed(() => (d.buildings.data.value as { features?: unknown[] } | undefined)?.features?.length ?? null)
const variants = computed(() => d.area.value?.variants ?? [])
const yes = (v: boolean | undefined) => (v ? t('studio.mechanisms.yes') : t('studio.mechanisms.no'))
const areaIssues = computed(() => design.errors.value.filter((e) => ['area_unknown', 'variant_unknown'].includes(e.code)))

/** the values a new station takes (the backend's: the research baseline, then the experiment's own template) */
const tpl = computed(() => (design.validation.value?.template ?? {}) as Record<string, unknown>)
type Num = 'mast_height_m' | 'sectors' | 'azimuth_deg' | 'downtilt_deg' | 'tx_power_dbm' | 'hypothetical_height_m'
const fields: { key: Num; label: string; unit: string; step: number }[] = [
  { key: 'tx_power_dbm', label: 'station.power', unit: 'dBm', step: 1 },
  { key: 'mast_height_m', label: 'station.mast', unit: 'm', step: 0.5 },
  { key: 'sectors', label: 'station.sectors', unit: '', step: 1 },
  { key: 'azimuth_deg', label: 'station.bearing', unit: '°', step: 5 },
  { key: 'downtilt_deg', label: 'station.downtilt', unit: '°', step: 1 },
]
function value(key: Num): number | null {
  const v = tpl.value[key]
  return typeof v === 'number' ? v : null
}
/** one template value (a plain field of the configuration; the backend checks it) */
function setTemplate(key: Num | 'allow_hypothetical', raw: unknown): void {
  if (key === 'allow_hypothetical') {
    studio.edit((x) => (x.template = { ...tpl.value, ...x.template, allow_hypothetical: !!raw }))
    return
  }
  const v = typeof raw === 'number' ? raw : Number(raw)
  if (!Number.isFinite(v)) return
  studio.edit((x) => (x.template = { ...tpl.value, ...x.template, [key]: key === 'sectors' ? Math.round(v) : v }))
}
const templateErrors = computed(() => design.errors.value.filter((e) => (e.field ?? '').startsWith('template')))
const fieldError = (key: string) => {
  const e = templateErrors.value.find((x) => (x.field ?? '').endsWith(key))
  return e ? issueText(t, te, e) : null
}
</script>

<template>
  <div class="sh" data-testid="area-sheet">
    <StateBlock v-if="d.areas.isPending.value" kind="loading" :title="t('common.loading')" compact class="sh__state" />
    <StateBlock v-else-if="d.areas.isError.value" kind="error" :title="t('studio.area.failed')" :text="t('common.offline')" compact class="sh__state">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="d.areas.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <StateBlock v-else-if="!d.area.value" kind="empty" :title="t('studio.area.none')" :text="t('studio.area.noneText')" compact class="sh__state">
      <RouterLink to="/study-area" class="at-btn at-btn--secondary at-btn--sm">{{ t('studio.area.open') }}</RouterLink>
    </StateBlock>
    <template v-else>
      <section class="at-sec">
        <p class="at-eyebrow">{{ t('studio.area.study') }}</p>
        <p class="sh__name"><bdi dir="ltr">{{ d.area.value.name }}</bdi></p>
        <p v-if="d.area.value.role" class="sh__role">{{ d.area.value.role }}</p>
        <dl class="sh__facts">
          <div><dt>{{ t('studio.area.buildings') }}</dt><dd class="num">{{ buildings ?? '…' }}</dd></div>
          <div><dt>{{ t('studio.area.ruleRoofs') }}</dt><dd class="num">{{ dataset?.rule_roofs ?? '…' }}</dd></div>
          <div v-if="dataset?.synthetic_percent != null"><dt>{{ t('studio.area.synthetic') }}</dt><dd><bdi dir="ltr" class="num">{{ dataset.synthetic_percent.toFixed(0) }} %</bdi></dd></div>
        </dl>
      </section>

      <section class="at-sec">
        <h3 class="at-sec__title">{{ t('studio.dataset.title') }} <span class="at-tag at-tag--warn">{{ t('studio.settings.trace') }}</span></h3>
        <v-menu location="bottom start" max-height="420">
          <template #activator="{ props: menu, isActive }">
            <button v-bind="menu" type="button" class="sh__select" :class="{ 'sh__select--open': isActive }" :disabled="actions.busy.value || !studio.config" :aria-label="t('studio.dataset.variant')" data-testid="dataset-variant">
              <span class="sh__select-label">{{ t('studio.dataset.variant') }}</span>
              <span class="sh__select-row"><bdi dir="ltr" class="sh__select-value">{{ studio.config?.variant ?? '—' }}</bdi><ChevronDown :size="15" aria-hidden="true" class="sh__chev" /></span>
            </button>
          </template>
          <div class="at-pop sh__pop">
            <v-list density="compact" bg-color="transparent" :aria-label="t('studio.dataset.variant')">
              <v-list-item v-for="v in variants" :key="v" :active="v === studio.config?.variant" @click="v !== studio.config?.variant && actions.setVariant(v)">
                <bdi dir="ltr" class="sh__item">{{ v }}</bdi>
              </v-list-item>
            </v-list>
          </div>
        </v-menu>
        <p class="at-note">{{ t('studio.dataset.rebindNote') }}</p>
        <p v-if="dataset?.synthetic_percent != null" class="at-callout" data-testid="synthetic-note">{{ t('studio.dataset.synthetic', { pct: dataset.synthetic_percent.toFixed(0) }) }}</p>
        <p v-if="actions.note.value" class="at-note at-note--warn" role="status" data-testid="design-note">{{ actions.note.value }}</p>
        <p v-if="actions.error.value" class="at-note at-note--bad" role="alert">{{ actions.error.value }}</p>
        <IssueList :errors="areaIssues" />
      </section>

      <section v-if="studio.config" class="at-sec" data-testid="template-section">
        <h3 class="at-sec__title">{{ t('studio.template.title') }} <span class="at-tag at-tag--warn">{{ t('studio.settings.trace') }}</span></h3>
        <p class="at-note">{{ t('studio.template.note') }}</p>
        <div class="sh__grid">
          <EngField
            v-for="f in fields"
            :key="f.key"
            :model-value="value(f.key)"
            :label="t(`studio.${f.label}`)"
            :unit="f.unit"
            :step="f.step"
            :integer="f.key === 'sectors'"
            :error="fieldError(f.key)"
            :testid="`template-${f.key}`"
            @commit="(v) => setTemplate(f.key, v)"
          />
        </div>
        <Toggle :model-value="!!tpl.allow_hypothetical" :label="t('studio.template.allowHypothetical')" show-label testid="template-allow" @update:model-value="(v) => setTemplate('allow_hypothetical', v)" />
        <EngField
          v-if="tpl.allow_hypothetical"
          :model-value="value('hypothetical_height_m')"
          :label="t('studio.station.hypHeight')"
          unit="m"
          :step="1"
          :placeholder="t('studio.template.hypPlaceholder')"
          :error="fieldError('hypothetical_height_m')"
          testid="template-hypothetical_height_m"
          @commit="(v) => setTemplate('hypothetical_height_m', v)"
        />
        <IssueList :errors="templateErrors" :warnings="design.warnings.value.filter((w) => (w.field ?? '').startsWith('template'))" />
        <div class="sh__row">
          <button type="button" class="at-btn at-btn--secondary" :disabled="!studio.stations.length || actions.busy.value" data-testid="template-apply-all" @click="actions.applyToAll()">{{ t('studio.template.applyAll') }}</button>
        </div>
        <p class="at-note">{{ t('studio.template.applyAllNote') }}</p>
      </section>

      <section v-if="dataset" class="at-sec" data-testid="mechanisms">
        <h3 class="at-sec__title">{{ t('studio.mechanisms.title') }}</h3>
        <dl class="at-rows">
          <div><dt>{{ t('studio.area.depth') }}</dt><dd class="num">{{ mech.max_depth ?? '—' }}</dd></div>
          <div><dt>{{ t('studio.area.reflection') }}</dt><dd>{{ yes(mech.specular_reflection) }}</dd></div>
          <div><dt>{{ t('studio.area.diffraction') }}</dt><dd>{{ yes(mech.diffraction) }}</dd></div>
          <div><dt>{{ t('studio.area.refraction') }}</dt><dd>{{ yes(mech.refraction) }}</dd></div>
          <div><dt>{{ t('studio.area.minRoof') }}</dt><dd><bdi dir="ltr" class="num">{{ dataset.site_rule.min_roof_height_m ?? '—' }} m</bdi></dd></div>
          <div><dt>{{ t('studio.area.minArea') }}</dt><dd><bdi dir="ltr" class="num">{{ dataset.site_rule.min_roof_area_m2 ?? '—' }} m²</bdi></dd></div>
          <div><dt>{{ t('studio.area.spacing') }}</dt><dd><bdi dir="ltr" class="num">{{ dataset.site_rule.min_spacing_m ?? '—' }} m</bdi></dd></div>
          <div><dt>{{ t('studio.area.position') }}</dt><dd><bdi dir="ltr">{{ dataset.site_rule.antenna_position ?? '—' }}</bdi></dd></div>
        </dl>
        <p class="at-note">{{ t('studio.mechanisms.readOnly') }}</p>
      </section>

      <section v-if="studio.config" class="at-sec">
        <h3 class="at-sec__title">{{ t('studio.reset.title') }}</h3>
        <div class="sh__row">
          <button type="button" class="at-btn at-btn--secondary" :disabled="actions.busy.value" data-testid="reset-baseline" @click="actions.resetBaseline()"><RotateCcw :size="15" aria-hidden="true" />{{ t('studio.reset.baseline') }}</button>
        </div>
        <p class="at-note">{{ t('studio.reset.baselineNote') }}</p>
        <p class="at-note">{{ t('studio.reset.undoNote') }}</p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.sh {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
}
.sh__state {
  margin: 12px 16px;
}
.sh__name {
  font-size: 1.125rem;
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.sh__role {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.sh__facts {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 12px;
  margin-block-start: 4px;
}
.sh__facts dt {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.sh__facts dd {
  font-family: var(--font-display);
  font-size: 1.25rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.sh__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}
.sh__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.sh__row .at-btn {
  white-space: normal;
  block-size: auto;
  min-block-size: 34px;
  padding-block: 6px;
  text-align: start;
}
.sh__select {
  display: grid;
  gap: 2px;
  inline-size: 100%;
  padding: 6px 10px;
  border-radius: 8px;
  text-align: start;
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
  transition: border-color 120ms ease-out;
}
.sh__select:hover:not(:disabled),
.sh__select--open {
  border-color: rgb(var(--v-theme-ink-2));
}
.sh__select:disabled {
  border-style: dashed;
  border-color: rgb(var(--v-theme-border-strong));
  cursor: not-allowed;
}
.sh__select-label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.sh__select-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.sh__select-value {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.875rem;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
  text-align: start;
}
.sh__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.sh__item {
  font-size: 0.875rem;
}
/* a long list scrolls inside its popover (it never runs past the window) */
.sh__pop {
  max-block-size: min(420px, calc(100dvh - 96px));
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
