<script setup lang="ts">
/**
 * Stage 1, Area: the study area and the dataset the experiment is built on (another height variant is re-bound by
 * the core: bns.app.design_actions), the share of synthetic heights, the site rule and the propagation mechanisms
 * (read-only, from the configuration files). Every number is the backend's.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useDesignActions } from '@/features/studio/actions'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '../ui/Issues.vue'
import { useStudioStore } from '@/features/studio/store'

import StateBlock from '../ui/StateBlock.vue'

const { t } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const actions = useDesignActions()

const dataset = computed(() => design.validation.value?.dataset ?? null)
const mech = computed(() => (dataset.value?.mechanisms ?? {}) as { max_depth?: number; specular_reflection?: boolean; diffraction?: boolean; refraction?: boolean })
const buildings = computed(() => (d.buildings.data.value as { features?: unknown[] } | undefined)?.features?.length ?? null)
const variants = computed(() => d.area.value?.variants ?? [])
const yes = (v: boolean | undefined) => (v ? t('studio.mechanisms.yes') : t('studio.mechanisms.no'))
const areaIssues = computed(() => ({ errors: design.errors.value.filter((e) => ['area_unknown', 'variant_unknown'].includes(e.code)), warnings: [] }))
</script>

<template>
  <div class="as" data-testid="b-area-sheet">
    <StateBlock v-if="d.areas.isPending.value" kind="loading" :title="t('common.loading')" compact />
    <StateBlock v-else-if="d.areas.isError.value" kind="error" :title="t('protoB.area.failed')" :text="t('common.offline')" compact />
    <template v-else-if="d.area.value">
      <section class="b-sec">
        <p class="b-eyebrow">{{ t('protoB.area.study') }}</p>
        <p class="as__name"><bdi dir="ltr">{{ d.area.value.name }}</bdi></p>
        <p class="as__role">{{ d.area.value.role ?? '' }}</p>
        <dl class="b-facts">
          <div><dt>{{ t('protoB.area.buildings') }}</dt><dd class="b-num">{{ buildings ?? '…' }}</dd></div>
          <div><dt>{{ t('protoB.area.ruleRoofs') }}</dt><dd class="b-num">{{ dataset?.rule_roofs ?? '…' }}</dd></div>
          <div v-if="dataset?.synthetic_percent != null"><dt>{{ t('protoB.area.synthetic') }}</dt><dd class="b-num" dir="ltr">{{ dataset.synthetic_percent.toFixed(0) }} %</dd></div>
        </dl>
      </section>

      <section class="b-sec">
        <h3 class="b-sec__title">{{ t('studio.dataset.title') }} <span class="b-tag b-tag--trace">{{ t('studio.settings.trace') }}</span></h3>
        <v-menu location="bottom start" max-height="420">
          <template #activator="{ props: menu }">
            <button v-bind="menu" type="button" class="b-select" :disabled="actions.busy.value" :aria-label="t('studio.dataset.variant')" data-testid="b-variant">
              <span class="b-select__label">{{ t('studio.dataset.variant') }}</span>
              <bdi dir="ltr" class="b-select__value">{{ studio.config?.variant ?? '—' }}</bdi>
            </button>
          </template>
          <div class="b-pop">
            <v-list density="compact" bg-color="transparent">
              <v-list-item v-for="v in variants" :key="v" :active="v === studio.config?.variant" @click="v !== studio.config?.variant && actions.setVariant(v)">
                <bdi dir="ltr" class="tw:text-sm">{{ v }}</bdi>
              </v-list-item>
            </v-list>
          </div>
        </v-menu>
        <p class="b-note">{{ t('studio.dataset.rebindNote') }}</p>
        <p v-if="dataset?.synthetic_percent != null" class="b-callout" data-testid="b-synthetic">{{ t('studio.dataset.synthetic', { pct: dataset.synthetic_percent.toFixed(0) }) }}</p>
        <p v-if="actions.note.value" class="b-note b-note--warn" role="status">{{ actions.note.value }}</p>
        <p v-if="actions.error.value" class="b-note b-note--bad" role="alert">{{ actions.error.value }}</p>
        <IssueList v-bind="areaIssues" />
      </section>

      <section v-if="dataset" class="b-sec">
        <h3 class="b-sec__title">{{ t('studio.mechanisms.title') }}</h3>
        <dl class="b-rows">
          <div><dt>{{ t('protoB.area.depth') }}</dt><dd class="b-num">{{ mech.max_depth ?? '—' }}</dd></div>
          <div><dt>{{ t('protoB.area.reflection') }}</dt><dd>{{ yes(mech.specular_reflection) }}</dd></div>
          <div><dt>{{ t('protoB.area.diffraction') }}</dt><dd>{{ yes(mech.diffraction) }}</dd></div>
          <div><dt>{{ t('protoB.area.refraction') }}</dt><dd>{{ yes(mech.refraction) }}</dd></div>
          <div><dt>{{ t('protoB.area.minRoof') }}</dt><dd><bdi dir="ltr" class="b-num">{{ dataset.site_rule.min_roof_height_m ?? '—' }} m</bdi></dd></div>
          <div><dt>{{ t('protoB.area.minArea') }}</dt><dd><bdi dir="ltr" class="b-num">{{ dataset.site_rule.min_roof_area_m2 ?? '—' }} m²</bdi></dd></div>
          <div><dt>{{ t('protoB.area.spacing') }}</dt><dd><bdi dir="ltr" class="b-num">{{ dataset.site_rule.min_spacing_m ?? '—' }} m</bdi></dd></div>
          <div><dt>{{ t('protoB.area.position') }}</dt><dd><bdi dir="ltr">{{ dataset.site_rule.antenna_position ?? '—' }}</bdi></dd></div>
        </dl>
        <p class="b-note">{{ t('studio.mechanisms.readOnly') }}</p>
      </section>
    </template>
    <StateBlock v-else kind="empty" :title="t('protoB.area.none')" :text="t('protoB.area.noneText')" compact />
  </div>
</template>

<style scoped>
.as {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.as__name {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.as__role {
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  margin-block-end: 8px;
}
</style>
