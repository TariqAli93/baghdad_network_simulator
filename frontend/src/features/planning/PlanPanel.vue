<script setup lang="ts">
/**
 * The start sheet of Network Planning: the recorded site-plan runs of the active project, then the chosen band's result
 * first (sites selected, final coverage against its target, density reached, why the greedy stopped), every band of the
 * plan in one table (a row chooses the band), the selected sites in selection order, and the plan's candidate rule.
 * Recorded stop reasons are shown in Arabic when the backend translated them (bns.i18n), else as recorded. The site
 * count is a sufficient set found by a heuristic over these candidates, never a minimum. Without a plan, the empty
 * state holds "Plan sites" and "Approximate" (the screen toolbar then leaves its pair out, PlanningPage.vue).
 */
import { CircleCheck, MapPin, Play, Sparkles, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { PlanBand } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import AnSection from '@/features/analysis/AnSection.vue'
import { usePlanningData } from '@/features/planning/data'
import { usePlanningStore } from '@/features/planning/store'
import type { StudioRequest } from '@/features/studio/store'
import { categoryLabel, errorInfo } from '@/features/projects/util'
import { ghz, pct, stamp } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const emit = defineEmits<{ focusSite: [id: string]; studio: [what: StudioRequest] }>()
const { t, te } = useI18n()
const store = usePlanningStore()
const ui = useUiStore()
const d = usePlanningData()

const rule = computed(() => (d.plan.value?.candidate_rule ?? {}) as Record<string, unknown>)
const timing = computed(() => (d.plan.value?.timing ?? {}) as Record<string, unknown>)
const cat = (c: string | null) => categoryLabel(c, t, te)
const color = (id: string) => d.colors.value[id] ?? 'transparent'
const overrides = computed(() => Object.keys(d.plan.value?.overrides_for_sensitivity ?? {}).length > 0)

/** the recorded stop reason in the interface language (the backend translates known reasons; others stay English) */
function reason(b: Pick<PlanBand, 'stopped_because' | 'stopped_because_ar'>): { text: string; ar: boolean } {
  const ar = ui.lang === 'ar' && !!b.stopped_because_ar && b.stopped_because_ar !== b.stopped_because
  return { text: (ar ? b.stopped_because_ar : b.stopped_because) ?? '—', ar }
}
function explanation(b: PlanBand): { text: string; ar: boolean } | null {
  if (!b.stop_explanation) return null
  const ar = ui.lang === 'ar' && !!b.stop_explanation_ar && b.stop_explanation_ar !== b.stop_explanation
  return { text: (ar ? b.stop_explanation_ar : b.stop_explanation) ?? '', ar }
}
const englishReasons = computed(() => ui.lang === 'ar' && (d.plan.value?.bands ?? []).some((b) => !reason(b).ar))
const loadError = computed(() => {
  const e = d.plans.error.value
  if (!e) return null
  const info = errorInfo(e)
  return info.offline ? t('common.offline') : `${info.code ?? ''} ${info.message}`.trim()
})

function onPlanKey(e: KeyboardEvent, i: number): void {
  const list = d.areaPlans.value
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? list.length - 1 : null
  if (next === null || next < 0 || next >= list.length) return
  e.preventDefault()
  store.planRunId = list[next]!.run_id
  ;((e.currentTarget as HTMLElement).parentElement?.children[next] as HTMLElement | undefined)?.focus()
}
</script>

<template>
  <div class="pp">
    <StateBlock v-if="d.plans.isLoading.value" kind="loading" :title="t('planning.state.loading')" compact plain class="pp__state" />
    <StateBlock v-else-if="loadError" kind="error" :title="t('planning.state.failed')" :text="loadError" compact class="pp__state">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="d.plans.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <template v-else>
      <!-- the recorded plans of this project -->
      <AnSection id="pl-plans" :title="t('planning.recorded')" dense>
        <StateBlock v-if="!d.areaPlans.value.length" kind="empty" :title="t('planning.state.noPlans')" :text="t('planning.noPlans')" compact data-testid="plan-empty">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" :title="t('planning.runHint')" data-testid="plan-run" @click="emit('studio', 'autoplan')"><Play :size="14" aria-hidden="true" />{{ t('planning.run') }}</button>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('planning.approximateHint')" data-testid="plan-approximate" @click="emit('studio', 'distribute')"><Sparkles :size="14" aria-hidden="true" />{{ t('planning.approximate') }}</button>
        </StateBlock>
        <ul v-else role="listbox" :aria-label="t('planning.plans')" class="pp__plans">
          <li
            v-for="(p, i) in d.areaPlans.value"
            :key="p.run_id"
            role="option"
            :aria-selected="d.plan.value?.run_id === p.run_id"
            :tabindex="d.plan.value?.run_id === p.run_id ? 0 : -1"
            class="pp__plan"
            :title="p.run_id"
            @click="store.planRunId = p.run_id"
            @keydown.enter.prevent="store.planRunId = p.run_id"
            @keydown="onPlanKey($event, i)"
          >
            <span class="pp__plan-top">
              <bdi dir="ltr" class="num pp__date">{{ stamp(p.created_utc) }}</bdi>
              <ClassificationBadge :result="d.classification.value.get(p.run_id)?.result ?? p.label" :label="p.label" compact />
            </span>
            <bdi dir="ltr" class="pp__variant" :title="p.variant ?? ''">{{ p.variant ?? '—' }}</bdi>
            <span class="pp__plan-meta">
              <bdi dir="ltr">{{ p.profile ?? '—' }} · {{ p.backend }}</bdi>
              <span>{{ t('planning.candidates', { n: p.candidates }) }}</span>
            </span>
          </li>
        </ul>
        <div v-if="d.otherAreas.value.length" class="pp__others">
          <p class="at-note">{{ t('planning.otherAreas', { n: d.otherPlans.value }) }}</p>
          <button v-for="o in d.otherAreas.value" :key="o.name" type="button" class="pp__other" :title="t('planning.switchProject')" @click="ui.activeArea = o.name">
            <bdi dir="ltr" class="pp__other-name">{{ o.name }}</bdi><span class="num">{{ o.n }}</span>
          </button>
        </div>
      </AnSection>

      <template v-if="d.plan.value">
        <!-- the chosen band: key figures first -->
        <AnSection v-if="d.band.value" id="pl-band" :title="t('planning.bandResult')" dense data-testid="plan-band">
          <template #title>
            <span class="pp__sw" :style="{ background: color(d.band.value.scenario_id) }" aria-hidden="true" />
            <Qty :value="ghz(d.band.value.frequency_hz)" unit="GHz" />
            <span class="pp__band-label">{{ d.band.value.label ?? d.band.value.scenario_id }}</span>
          </template>
          <div class="pp__figures">
            <KeyFigure :label="t('planning.sitesSelected')" :value="d.band.value.sites" :note="t('planning.notMinimum')" />
            <KeyFigure :label="t('planning.coverage')" :value="pct(d.band.value.coverage_after.at(-1))" unit="%" :note="d.band.value.target != null ? t('planning.targetOf', { target: pct(d.band.value.target, 0) }) : null" />
            <KeyFigure :label="t('planning.densityLabel')" :value="d.band.value.site_density_per_km2" unit="/km²" size="md" />
          </div>
          <p class="pp__stop">
            <span class="at-tag" :class="d.band.value.target_reached ? 'at-tag--ok' : 'at-tag--warn'">
              <component :is="d.band.value.target_reached ? CircleCheck : TriangleAlert" :size="12" aria-hidden="true" />
              {{ d.band.value.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached') }}
            </span>
            <span class="pp__reason">
              <span class="pp__quiet">{{ `${t('planning.stop')}: ` }}</span>
              <bdi :dir="reason(d.band.value).ar ? 'auto' : 'ltr'" :lang="reason(d.band.value).ar ? 'ar' : 'en'">{{ reason(d.band.value).text }}</bdi>
              <template v-if="explanation(d.band.value)">
                · <bdi :dir="explanation(d.band.value)!.ar ? 'auto' : 'ltr'" class="pp__quiet">{{ explanation(d.band.value)!.text }}</bdi>
              </template>
            </span>
          </p>
          <p v-if="d.criterion.value" class="at-note">
            <bdi dir="ltr" class="num">SINR ≥ {{ String(d.criterion.value.thresholdDb ?? '—').replace('-', '−') }} dB</bdi> · {{ t('planning.load') }}
            <bdi dir="ltr" class="num">{{ d.criterion.value.load ?? '—' }}</bdi>
          </p>
          <p v-if="d.criterion.value?.overrides || overrides" class="at-callout pp__sens">{{ t('planning.overrides') }}</p>
        </AnSection>

        <!-- every band of the plan: a row chooses the band -->
        <AnSection id="pl-bands" :title="t('planning.bands')" dense>
          <div class="pp__scroll">
            <table class="at-table at-table--compact pp__table">
              <caption class="tw:sr-only">{{ t('planning.bandsCaption') }}</caption>
              <thead>
                <tr>
                  <th scope="col">{{ t('planning.band') }}</th>
                  <th scope="col" class="num">{{ t('planning.sites') }}</th>
                  <th scope="col" class="num">{{ t('planning.coverage') }} <span class="pp__unit">%</span></th>
                  <th scope="col" class="num">{{ t('planning.target') }} <span class="pp__unit">%</span></th>
                  <th scope="col" class="num" :title="t('planning.densityNote')"><bdi dir="ltr">/km²</bdi></th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="b in d.plan.value.bands"
                  :key="b.scenario_id"
                  tabindex="0"
                  :aria-selected="d.band.value?.scenario_id === b.scenario_id"
                  :data-band="b.scenario_id"
                  @click="store.band = b.scenario_id"
                  @keydown.enter.prevent="store.band = b.scenario_id"
                  @keydown.space.prevent="store.band = b.scenario_id"
                >
                  <td>
                    <span class="pp__cell-band" :title="b.label ?? b.scenario_id">
                      <span class="pp__sw" :style="{ background: color(b.scenario_id) }" aria-hidden="true" />
                      <bdi dir="ltr" class="num">{{ ghz(b.frequency_hz) }} <span class="pp__quiet">GHz</span></bdi>
                    </span>
                  </td>
                  <td class="num pp__strong">{{ b.sites ?? '—' }}</td>
                  <td class="num">
                    <span class="pp__cov">
                      <component
                        :is="b.target_reached ? CircleCheck : TriangleAlert"
                        :size="12"
                        :class="b.target_reached ? 'pp__ok' : 'pp__warn'"
                        :aria-label="`${b.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached')}: ${reason(b).text}`"
                        role="img"
                      />
                      <bdi dir="ltr">{{ pct(b.coverage_after.at(-1)) ?? '—' }}</bdi>
                    </span>
                  </td>
                  <td class="num pp__quiet">{{ pct(b.target, 0) ?? '—' }}</td>
                  <td class="num">{{ b.site_density_per_km2 ?? '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <template #notes>
            <p>{{ t('planning.densityNote') }}</p>
            <p v-if="englishReasons">{{ t('planning.recordedEnglish') }}</p>
          </template>
        </AnSection>

        <!-- the selected sites of the chosen band, in selection order -->
        <AnSection v-if="d.band.value" id="pl-sites" :title="t('planning.selectedSites')" dense>
          <p v-if="!d.sites.value.length" class="at-note">{{ t('planning.noSites') }}</p>
          <ol v-else class="pp__sites">
            <li v-for="s in d.sites.value" :key="s.id">
              <button type="button" class="pp__site" :aria-pressed="store.selectedSite === s.id" :disabled="!s.roof" :aria-describedby="s.roof ? undefined : `pl-noroof-${s.order}`" @click="emit('focusSite', s.id)">
                <span class="pp__order num" aria-hidden="true">{{ s.order }}</span>
                <span class="pp__site-body">
                  <bdi dir="ltr" class="pp__site-id">{{ s.id }}</bdi>
                  <template v-if="s.roof">
                    <bdi dir="ltr" class="pp__quiet pp__small">{{ s.roof.buildingId ?? '—' }}</bdi>
                    <span class="pp__quiet pp__small">
                      {{ t('planning.roof') }} <Qty :value="s.roof.roofHeightM?.toFixed(1)" unit="m" /> ({{ cat(s.roof.roofCategory) }}) ·
                      {{ t('planning.antenna') }} <Qty :value="s.roof.antennaHeightM?.toFixed(1)" unit="m" />
                    </span>
                  </template>
                  <span v-else :id="`pl-noroof-${s.order}`" class="pp__warn pp__small">{{ t('planning.noRoof') }}</span>
                </span>
                <MapPin v-if="s.roof" :size="14" class="pp__pin" aria-hidden="true" />
              </button>
            </li>
          </ol>
        </AnSection>

        <!-- the plan's candidate rule, as recorded -->
        <AnSection v-if="d.plan.value.candidate_rule" id="pl-rule" :title="t('planning.rule.title')" dense testid="plan-rule">
          <dl class="at-rows pp__rule">
            <div><dt>{{ t('planning.rule.minHeight') }}</dt><dd><Qty :value="rule.min_height_m as number" unit="m" /></dd></div>
            <div><dt>{{ t('planning.rule.spacing') }}</dt><dd><Qty :value="rule.min_spacing_m as number" unit="m" /></dd></div>
            <div><dt>{{ t('planning.rule.categories') }}</dt><dd>{{ ((rule.height_categories as string[]) ?? []).map(cat).join(ui.lang === 'ar' ? '، ' : ', ') || '—' }}</dd></div>
            <div><dt>{{ t('planning.rule.mast') }}</dt><dd><Qty :value="rule.mast_height_m as number" unit="m" /></dd></div>
            <div><dt>{{ t('planning.rule.position') }}</dt><dd><bdi dir="ltr" lang="en">{{ rule.antenna_position ?? '—' }}</bdi></dd></div>
            <div><dt>{{ t('planning.rule.maxCandidates') }}</dt><dd class="num">{{ rule.max_candidates ?? '—' }}</dd></div>
            <div><dt>{{ t('planning.rule.objective') }}</dt><dd><bdi dir="ltr" lang="en" class="pp__regular">{{ d.plan.value.objective ?? '—' }}</bdi></dd></div>
            <div>
              <dt>{{ t('planning.rule.overrides') }}</dt>
              <dd>
                <bdi v-if="overrides" dir="ltr" class="pp__sens-text">{{ JSON.stringify(d.plan.value.overrides_for_sensitivity) }}</bdi>
                <span v-else>{{ t('planning.rule.none') }}</span>
              </dd>
            </div>
            <div><dt>{{ t('planning.rule.timing') }}</dt><dd><Qty :value="timing.trace_wall_seconds as number" unit="s" /> / <Qty :value="timing.selection_seconds as number" unit="s" /></dd></div>
          </dl>
        </AnSection>
      </template>
    </template>
  </div>
</template>

<style scoped>
.pp {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  font-size: 0.8125rem;
}
.pp__state {
  margin: 12px 16px;
}
.pp__plans {
  display: grid;
  gap: 2px;
  margin-inline: -8px;
}
.pp__plan {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 120ms ease-out;
}
.pp__plan:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.pp__plan[aria-selected='true'] {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 3px 0 0 rgb(var(--v-theme-ink));
}
:global([dir='rtl']) .pp__plan[aria-selected='true'] {
  box-shadow: inset -3px 0 0 rgb(var(--v-theme-ink));
}
.pp__plan:focus-visible {
  outline-offset: -2px;
}
.pp__plan-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.pp__date {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.pp__variant {
  overflow: hidden;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-2));
}
.pp__plan-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.pp__others {
  display: grid;
  gap: 4px;
}
.pp__other {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-inline-size: 0;
  padding: 4px 8px;
  border-radius: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink));
  text-decoration: underline;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.6);
  text-underline-offset: 3px;
}
.pp__other:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.pp__other-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pp__sw {
  flex: none;
  inline-size: 10px;
  block-size: 10px;
  border-radius: 50%;
}
.pp__band-label {
  overflow: hidden;
  font-size: 0.75rem;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-3));
}
.pp__figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(92px, 1fr));
  gap: 12px 16px;
  padding: 12px 14px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.pp__stop {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  font-size: 0.8125rem;
  line-height: 1.5;
}
.pp__reason {
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.pp__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.pp__small {
  font-size: 0.75rem;
}
.pp__strong {
  font-weight: 600;
}
.pp__ok {
  color: rgb(var(--v-theme-success));
}
.pp__warn {
  color: rgb(var(--v-theme-warning));
}
.pp__sens {
  color: rgb(var(--v-theme-class-sensitivity));
  background: rgba(var(--v-theme-class-sensitivity), 0.07);
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-class-sensitivity), 0.3);
}
.pp__sens-text {
  color: rgb(var(--v-theme-class-sensitivity));
}
.pp__scroll {
  overflow-x: auto;
  margin-inline: -8px;
}
.pp__table th,
.pp__table td {
  white-space: nowrap;
}
.pp__unit {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.pp__cell-band {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.pp__cov {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.pp__sites {
  display: grid;
  gap: 2px;
  margin-inline: -8px;
}
.pp__site {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  inline-size: 100%;
  padding: 8px;
  border-radius: 8px;
  text-align: start;
  transition: background-color 120ms ease-out;
}
.pp__site:hover:not(:disabled) {
  background: rgba(var(--v-theme-ink), 0.06);
}
.pp__site[aria-pressed='true'] {
  background: rgb(var(--v-theme-selected-bg));
}
.pp__site:disabled {
  cursor: not-allowed;
}
.pp__order {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 22px;
  block-size: 22px;
  border-radius: 50%;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.pp__site:disabled .pp__order {
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.pp__site-body {
  display: grid;
  flex: 1;
  gap: 1px;
  min-inline-size: 0;
}
.pp__site-id {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.pp__pin {
  flex: none;
  margin-block-start: 3px;
  color: rgb(var(--v-theme-ink-3));
}
.pp__rule > div {
  grid-template-columns: minmax(110px, 44%) minmax(0, 1fr);
}
.pp__regular {
  font-weight: 400;
}
</style>
