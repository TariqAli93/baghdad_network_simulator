<script setup lang="ts">
/**
 * Start panel of Network Planning: the recorded site-plan runs of the active project, the per-band greedy
 * results of the chosen plan (sites, final coverage, target, stop reason, sites/km² reached), and the selected
 * sites of the chosen band in selection order. Recorded stop reasons are shown as recorded (English).
 */
import { MapPin } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ClassificationBadge from '@/components/ClassificationBadge.vue'
import Qty from '@/components/Qty.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { ghz, stamp } from '@/features/projects/util'
import { usePlanningData } from '@/features/planning/data'
import { usePlanningStore } from '@/features/planning/store'
import { useUiStore } from '@/stores/ui'

const emit = defineEmits<{ focusSite: [id: string] }>()
const { t, te } = useI18n()
const store = usePlanningStore()
const ui = useUiStore()
const d = usePlanningData()

const pct = (v: number | null | undefined, digits = 1) => (v == null ? null : (v * 100).toFixed(digits))
const rule = computed(() => (d.plan.value?.candidate_rule ?? {}) as Record<string, unknown>)
const timing = computed(() => (d.plan.value?.timing ?? {}) as Record<string, unknown>)
const cat = (c: string | null) => (c && te(`studyArea.category.${c}`) ? t(`studyArea.category.${c}`) : (c ?? '—'))

function onPlanKey(e: KeyboardEvent, i: number): void {
  const list = d.areaPlans.value
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : null
  if (next === null || next < 0 || next >= list.length) return
  e.preventDefault()
  store.planRunId = list[next]!.run_id
  ;((e.currentTarget as HTMLElement).parentElement?.children[next] as HTMLElement | undefined)?.focus()
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <div class="tw:flex tw:h-[34px] tw:shrink-0 tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-3">
      <h2 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('planning.plans') }}</h2>
      <span class="num tw:text-2xs tw:text-ink-3">{{ d.areaPlans.value.length }}</span>
    </div>

    <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
      <div v-if="d.otherAreas.value.length" class="tw:border-b tw:border-line tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">
        <p>{{ t('planning.otherAreas', { n: d.otherPlans.value }) }}</p>
        <button
          v-for="o in d.otherAreas.value"
          :key="o.name"
          type="button"
          class="other tw:mt-1 tw:flex tw:w-full tw:items-center tw:justify-between tw:gap-2 tw:rounded-sm tw:px-1.5 tw:py-0.5"
          :title="t('planning.switchProject')"
          @click="ui.activeProject = o.name"
        >
          <bdi dir="ltr" class="mono tw:truncate">{{ o.name }}</bdi>
          <span class="num tw:shrink-0">{{ o.n }}</span>
        </button>
      </div>
      <QueryState :loading="d.plans.isLoading.value" :error="d.plans.error.value" :empty="!d.areaPlans.value.length" :empty-text="t('planning.noPlans')" compact @retry="d.plans.refetch()">
        <ul role="listbox" :aria-label="t('planning.plans')" class="tw:grid tw:list-none tw:gap-0.5 tw:p-1.5">
          <li
            v-for="(p, i) in d.areaPlans.value"
            :key="p.run_id"
            role="option"
            :aria-selected="d.plan.value?.run_id === p.run_id"
            :tabindex="d.plan.value?.run_id === p.run_id ? 0 : -1"
            class="plan tw:cursor-pointer tw:rounded-control tw:px-2.5 tw:py-1.5"
            :class="{ 'plan--on': d.plan.value?.run_id === p.run_id }"
            :title="p.run_id"
            @click="store.planRunId = p.run_id"
            @keydown.enter.prevent="store.planRunId = p.run_id"
            @keydown="onPlanKey($event, i)"
          >
            <div class="tw:flex tw:items-center tw:gap-2">
              <bdi dir="ltr" class="num tw:text-xs tw:font-medium tw:text-ink">{{ stamp(p.created_utc) }}</bdi>
              <span class="tw:ms-auto tw:min-w-0"><ClassificationBadge :result="d.classification.value.get(p.run_id)?.result ?? p.label" :label="p.label" /></span>
            </div>
            <bdi dir="ltr" class="mono tw:mt-0.5 tw:block tw:truncate tw:text-2xs! tw:text-ink-2" :title="p.variant ?? ''">{{ p.variant ?? '—' }}</bdi>
            <div class="tw:mt-0.5 tw:flex tw:flex-wrap tw:gap-x-2 tw:text-2xs tw:text-ink-3">
              <bdi dir="ltr" class="mono">{{ p.profile ?? '—' }} · {{ p.backend }}</bdi>
              <span>{{ t('planning.candidates', { n: p.candidates }) }}</span>
            </div>
          </li>
        </ul>

        <template v-if="d.plan.value">
          <section v-if="d.plan.value.candidate_rule" class="tw:border-t tw:border-line tw:px-3 tw:py-2.5 tw:text-2xs" aria-labelledby="pl-rule" data-testid="plan-rule">
            <h3 id="pl-rule" class="tw:mb-1 tw:text-xs tw:font-semibold tw:text-ink">{{ t('planning.rule.title') }}</h3>
            <dl class="rule">
              <dt>{{ t('planning.rule.minHeight') }}</dt>
              <dd><Qty :value="rule.min_height_m as number" unit="m" /></dd>
              <dt>{{ t('planning.rule.spacing') }}</dt>
              <dd><Qty :value="rule.min_spacing_m as number" unit="m" /></dd>
              <dt>{{ t('planning.rule.categories') }}</dt>
              <dd>{{ ((rule.height_categories as string[]) ?? []).map(cat).join(', ') || '—' }}</dd>
              <dt>{{ t('planning.rule.mast') }}</dt>
              <dd><Qty :value="rule.mast_height_m as number" unit="m" /></dd>
              <dt>{{ t('planning.rule.position') }}</dt>
              <dd><bdi dir="ltr" lang="en">{{ rule.antenna_position ?? '—' }}</bdi></dd>
              <dt>{{ t('planning.rule.maxCandidates') }}</dt>
              <dd class="num">{{ rule.max_candidates ?? '—' }}</dd>
              <dt>{{ t('planning.rule.objective') }}</dt>
              <dd><bdi dir="ltr" lang="en">{{ d.plan.value.objective ?? '—' }}</bdi></dd>
              <dt>{{ t('planning.rule.overrides') }}</dt>
              <dd>
                <bdi v-if="Object.keys(d.plan.value.overrides_for_sensitivity ?? {}).length" dir="ltr" class="mono tw:text-class-sensitivity">{{ JSON.stringify(d.plan.value.overrides_for_sensitivity) }}</bdi>
                <span v-else>{{ t('planning.rule.none') }}</span>
              </dd>
              <dt>{{ t('planning.rule.timing') }}</dt>
              <dd><Qty :value="timing.trace_wall_seconds as number" unit="s" /> / <Qty :value="timing.selection_seconds as number" unit="s" /></dd>
            </dl>
          </section>
          <section class="tw:border-t tw:border-line tw:pt-2.5" aria-labelledby="pl-bands">
            <div class="tw:flex tw:items-baseline tw:justify-between tw:gap-2 tw:px-3">
              <h3 id="pl-bands" class="tw:text-xs tw:font-semibold tw:text-ink">{{ t('planning.bands') }}</h3>
              <bdi v-if="d.criterion.value" dir="ltr" class="num tw:text-2xs tw:text-ink-3">
                SINR ≥ {{ d.criterion.value.thresholdDb ?? '—' }} dB · {{ t('planning.load') }} {{ d.criterion.value.load ?? '—' }}
              </bdi>
            </div>
            <p v-if="d.criterion.value?.overrides" class="tw:px-3 tw:text-2xs tw:text-class-sensitivity">{{ t('planning.overrides') }}</p>
            <table class="tbl tw:mt-1.5 tw:w-full tw:text-xs">
              <thead class="tw:bg-surface-variant tw:text-ink-2">
                <tr>
                  <th class="tw:ps-3 tw:pe-1 tw:py-1 tw:text-start tw:font-medium">{{ t('planning.band') }}</th>
                  <th class="tw:px-1 tw:text-end tw:font-medium">{{ t('planning.sites') }}</th>
                  <th class="tw:px-1 tw:text-end tw:font-medium">{{ t('planning.coverage') }}</th>
                  <th class="tw:px-1 tw:text-end tw:font-medium">{{ t('planning.target') }}</th>
                  <th class="tw:pe-3 tw:ps-1 tw:text-end tw:font-medium" :title="t('planning.densityNote')">{{ t('planning.density') }}</th>
                </tr>
              </thead>
              <tbody>
                <template v-for="b in d.plan.value.bands" :key="b.scenario_id">
                  <tr
                    class="tbl__row tbl__row--main tw:cursor-pointer"
                    :class="{ 'tbl__row--on': d.band.value?.scenario_id === b.scenario_id }"
                    tabindex="0"
                    :aria-selected="d.band.value?.scenario_id === b.scenario_id"
                    @click="store.band = b.scenario_id"
                    @keydown.enter.prevent="store.band = b.scenario_id"
                  >
                    <td class="tw:ps-3 tw:pe-1 tw:pt-1.5">
                      <span class="tw:flex tw:items-center tw:gap-1.5" :title="b.label ?? b.scenario_id">
                        <span class="sw" :style="{ background: d.colors.value[b.scenario_id] ?? 'transparent' }" aria-hidden="true" />
                        <Qty :value="ghz(b.frequency_hz)" unit="GHz" />
                      </span>
                    </td>
                    <td class="tw:px-1 tw:pt-1.5 tw:text-end tw:font-semibold"><span class="num">{{ b.sites ?? '—' }}</span></td>
                    <td class="tw:px-1 tw:pt-1.5 tw:text-end"><Qty :value="pct(b.coverage_after.at(-1))" unit="%" /></td>
                    <td class="tw:px-1 tw:pt-1.5 tw:text-end tw:text-ink-2"><Qty :value="pct(b.target, 0)" unit="%" /></td>
                    <td class="tw:pe-3 tw:ps-1 tw:pt-1.5 tw:text-end"><span class="num">{{ b.site_density_per_km2 ?? '—' }}</span></td>
                  </tr>
                  <tr class="tbl__row tbl__row--sub" :class="{ 'tbl__row--on': d.band.value?.scenario_id === b.scenario_id }" @click="store.band = b.scenario_id">
                    <td colspan="5" class="tw:ps-3 tw:pe-3 tw:pb-1.5 tw:text-2xs">
                      <span class="tw:text-ink-3">{{ t('planning.stop') }}: </span>
                      <bdi :dir="ui.lang === 'ar' && b.stopped_because_ar !== b.stopped_because ? 'rtl' : 'ltr'" :lang="ui.lang === 'ar' && b.stopped_because_ar !== b.stopped_because ? 'ar' : 'en'" :class="b.target_reached ? 'tw:text-ok' : 'tw:text-warn'">{{ (ui.lang === 'ar' ? b.stopped_because_ar : b.stopped_because) ?? '—' }}</bdi>
                      <template v-if="b.stop_explanation">
                        <span class="tw:text-ink-3"> · </span><bdi :dir="ui.lang === 'ar' && b.stop_explanation_ar !== b.stop_explanation ? 'rtl' : 'ltr'" class="tw:text-ink-3">{{ ui.lang === 'ar' ? b.stop_explanation_ar : b.stop_explanation }}</bdi>
                      </template>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
            <p class="tw:px-3 tw:pt-1.5 tw:text-2xs tw:text-ink-3">{{ t('planning.densityNote') }}</p>
            <p class="tw:px-3 tw:pt-1 tw:text-2xs tw:text-ink-3">{{ t('planning.recordedEnglish') }}</p>
          </section>

          <section v-if="d.band.value" class="tw:mt-2 tw:border-t tw:border-line tw:pt-2.5 tw:pb-3" aria-labelledby="pl-sites">
            <h3 id="pl-sites" class="tw:px-3 tw:text-xs tw:font-semibold tw:text-ink">
              {{ t('planning.selectedSites') }} · <Qty :value="ghz(d.band.value.frequency_hz)" unit="GHz" />
            </h3>
            <p v-if="!d.sites.value.length" class="tw:px-3 tw:pt-1 tw:text-2xs tw:text-ink-3">{{ t('planning.noSites') }}</p>
            <ol v-else class="tw:mt-1 tw:grid tw:list-none tw:gap-0.5 tw:px-1.5">
              <li v-for="s in d.sites.value" :key="s.id">
                <button
                  type="button"
                  class="site tw:flex tw:w-full tw:items-start tw:gap-2 tw:rounded-control tw:px-1.5 tw:py-1 tw:text-start"
                  :class="{ 'site--on': store.selectedSite === s.id }"
                  :disabled="!s.roof"
                  @click="emit('focusSite', s.id)"
                >
                  <span class="order num tw:shrink-0">{{ s.order }}</span>
                  <span class="tw:min-w-0 tw:flex-1">
                    <bdi dir="ltr" class="mono tw:block tw:text-xs! tw:font-medium tw:text-ink">{{ s.id }}</bdi>
                    <span v-if="s.roof" class="tw:block tw:text-2xs tw:text-ink-3">
                      <bdi dir="ltr" class="mono">{{ s.roof.buildingId ?? '—' }}</bdi>
                      <span class="tw:block">
                        {{ t('planning.roof') }} <Qty :value="s.roof.roofHeightM?.toFixed(1)" unit="m" /> ({{ cat(s.roof.roofCategory) }}) ·
                        {{ t('planning.antenna') }} <Qty :value="s.roof.antennaHeightM?.toFixed(1)" unit="m" />
                      </span>
                    </span>
                    <span v-else class="tw:block tw:text-2xs tw:text-warn">{{ t('planning.noRoof') }}</span>
                  </span>
                  <MapPin v-if="s.roof" :size="13" class="tw:mt-0.5 tw:shrink-0 tw:text-ink-3" aria-hidden="true" />
                </button>
              </li>
            </ol>
          </section>
        </template>
      </QueryState>
    </div>
  </div>
</template>

<style scoped>
.rule {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 2px 10px;
}
.rule dt {
  color: rgb(var(--v-theme-ink-3));
}
.rule dd {
  min-width: 0;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink-2));
}
.plan {
  border: 1px solid transparent;
}
.plan:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.plan--on,
.plan--on:hover {
  background: rgb(var(--v-theme-primary) / 0.08);
  border-color: rgb(var(--v-theme-primary) / 0.35);
}
.tbl th {
  border-block-end: 1px solid rgb(var(--v-theme-border));
  white-space: nowrap;
}
.tbl__row--sub td {
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.tbl__row:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.tbl__row--on,
.tbl__row--on:hover {
  background: rgb(var(--v-theme-primary) / 0.08);
}
.sw {
  inline-size: 9px;
  block-size: 9px;
  border-radius: 2px;
  flex: none;
}
.other {
  color: rgb(var(--v-theme-primary));
}
.other:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.site:hover:not(:disabled) {
  background: rgb(var(--v-theme-surface-variant));
}
.site--on {
  background: rgb(var(--v-theme-primary) / 0.08);
}
.order {
  display: grid;
  place-items: center;
  inline-size: 18px;
  block-size: 18px;
  border-radius: 3px;
  font-size: 0.6875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  border: 1px solid rgb(var(--v-theme-border-strong));
}
</style>
