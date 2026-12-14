<script setup lang="ts">
/**
 * Automatic planning of a Studio design from the path-gain cache (the legacy workspace's "Automatic planning (more
 * than one transmitter): target, greedy from the cache, keep plan"). The backend runs the workspace's interference-
 * aware SINR greedy over every station of the design (bns.app.planning.plan_design) on the cached traces only: when a
 * trace is missing it refuses with the count, nothing is traced here. The result is a heuristic over these stations,
 * never a minimum site count. "Keep plan" emits a KeptPlan whose `patch` changes only the planned carrier's on/off on
 * the stations that transmit it (bns.app.planning.plan_patch); the parent (the Studio) applies it to the design as it
 * is then (applyKeptPlan, POST /planning/auto/apply), so edits made after the plan are kept. Answers that arrive for
 * an older design are ignored. Nothing is saved by this component. It fills the width of the sheet it sits in.
 *
 *   <AutoPlan :config="design" :carrier="carrierId" @keep="(plan) => …" />
 *   (optional: :disabled, :disabled-reason — why the parent cannot plan now, shown to the user)
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { autoPlanDesign, getAutoPlanStatus } from '@/api/generated/analysis/analysis'
import type { AutoPlan } from '@/api/generated/model'
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import StateBlock from '@/components/StateBlock.vue'
import { autoPlanState, designSignature, inRange, keptPlan, type KeptPlan } from '@/features/planning/reevaluate'
import { errorMessage, pct } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

const props = withDefaults(defineProps<{ config: Record<string, unknown> | null; carrier: string | null; disabled?: boolean; disabledReason?: string | null }>(), {
  disabled: false,
  disabledReason: null,
})
// stage: the Studio stage that supplies what the planner is missing (stations to choose from, their simulated results)
const emit = defineEmits<{ keep: [plan: KeptPlan]; stage: [id: 'stations' | 'simulate'] }>()
const { t } = useI18n()
const ui = useUiStore()

// the status follows the design: what it needs is a pure function of the configuration and the carrier
const designKey = computed(() => designSignature(props.config, props.carrier))
const status = useQuery({
  queryKey: ['autoPlanStatus', designKey],
  enabled: computed(() => !!designKey.value),
  staleTime: 30_000,
  retry: false,
  queryFn: ({ signal }) => getAutoPlanStatus({ config: props.config!, carrier: props.carrier! }, signal),
})

const target = ref<number | null>(null)
watch(
  () => status.data.value?.baseline_target,
  (v) => {
    if (target.value === null && typeof v === 'number') target.value = v
  },
  { immediate: true },
)
const range = computed(() => status.data.value?.ranges.coverage_target)
const targetOk = computed(() => target.value !== null && inRange(target.value, range.value))

const plan = ref<AutoPlan | null>(null)
const planKey = ref<string | null>(null)          // the design signature the plan was computed for
const planning = ref(false)
const planError = ref<string | null>(null)
watch(designKey, () => {
  plan.value = null
  planKey.value = null
  planError.value = null
})

async function run(): Promise<void> {
  if (!props.config || !props.carrier || !targetOk.value) return
  const key = designKey.value
  planning.value = true
  planError.value = null
  try {
    const answer = await autoPlanDesign({ config: props.config, carrier: props.carrier, target: target.value! })
    if (designKey.value !== key) return              // the design changed meanwhile: a late answer is ignored
    plan.value = answer
    planKey.value = key
  } catch (e) {
    if (designKey.value !== key) return
    plan.value = null
    planError.value = errorMessage(e, t('common.offline'))
    void status.refetch()
  } finally {
    planning.value = false
  }
}

function keep(): void {
  if (plan.value && planKey.value === designKey.value) emit('keep', keptPlan(plan.value))
}
function setTarget(v: number | string): void {
  if (typeof v === 'number') target.value = v
}

const state = computed(() => autoPlanState(status.data.value, plan.value, status.error.value))
const reason = (p: AutoPlan) => (ui.lang === 'ar' ? (p.stopped_because_ar ?? p.stopped_because) : p.stopped_because)
const statusError = computed(() => {
  const e = status.error.value
  return e ? errorMessage(e, t('common.offline')) : null
})
const targetError = computed(() => (targetOk.value ? null : t('planning.auto.targetRange', { min: range.value?.[0] ?? '—', max: range.value?.[1] ?? '—' })))
/** why planning cannot start now: the parent's reason, or a target outside the backend's range */
const runReason = computed(() => props.disabledReason || (props.disabled ? t('planning.auto.busy') : null) || (targetOk.value ? null : t('planning.auto.targetFirst')))
const keepReason = computed(() => props.disabledReason || (props.disabled ? t('planning.auto.busy') : null) || (plan.value && !plan.value.selected.length ? t('planning.auto.nothingSelected') : null))
</script>

<template>
  <section class="ap" data-testid="auto-plan" :data-state="state" :aria-label="t('planning.auto.title')">
    <header class="ap__head">
      <h3 class="ap__title">{{ t('planning.auto.title') }}</h3>
      <span class="at-tag">{{ t('planning.auto.fromCache') }}</span>
    </header>
    <p class="at-note">{{ t('planning.auto.heuristic') }}</p>

    <StateBlock v-if="!config || !carrier" kind="empty" :title="t('planning.auto.noDesign')" :text="t('planning.auto.noDesignText')" compact>
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="emit('stage', 'stations')">{{ t('studio.objective.goStations') }}</button>
    </StateBlock>
    <StateBlock v-else-if="state === 'loading'" kind="loading" :title="t('planning.auto.checking')" compact plain />
    <StateBlock v-else-if="state === 'error'" kind="error" :title="t('planning.auto.statusFailed', { message: statusError })" compact>
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="status.refetch()">{{ t('common.retry') }}</button>
    </StateBlock>
    <StateBlock v-else-if="state === 'unavailable'" kind="blocked" :title="t('planning.auto.needsTwo')" compact data-testid="auto-plan-unavailable">
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="emit('stage', 'stations')">{{ t('studio.objective.goStations') }}</button>
    </StateBlock>
    <StateBlock
      v-else-if="state === 'missing'"
      kind="blocked"
      :title="t('planning.auto.missingTitle')"
      :text="t('planning.auto.missing', { missing: status.data.value!.missing, jobs: status.data.value!.jobs })"
      compact
      data-testid="auto-plan-missing"
    >
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="auto-plan-go-simulate" @click="emit('stage', 'simulate')">{{ t('studio.objective.goSimulate') }}</button>
    </StateBlock>

    <template v-if="state === 'ready' || state === 'planned'">
      <div class="ap__run">
        <EngField :model-value="target" :label="t('planning.auto.target')" :step="0.01" :error="targetError" :disabled="disabled" :disabled-reason="disabledReason" testid="auto-plan-target" class="ap__target" @update:model-value="setTarget" />
        <ExplainedAction v-slot="{ disabled: off }" :reason="runReason">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="off || planning" :aria-busy="planning" data-testid="auto-plan-run" @click="run">
            <span v-if="planning" class="ap__spin at-spin" aria-hidden="true" />{{ t('planning.auto.run') }}
          </button>
        </ExplainedAction>
      </div>
      <p class="at-note">
        {{ t('planning.auto.candidates', { n: status.data.value!.candidates.length }) }} ·
        {{ t('planning.auto.cached', { n: status.data.value!.cached }) }}
        <template v-if="status.data.value!.baseline_target != null">
          · {{ t('planning.auto.baselineTarget') }} <bdi dir="ltr" class="num">{{ pct(status.data.value!.baseline_target, 0) }} %</bdi>
        </template>
      </p>
    </template>
    <p v-if="planError" class="at-callout at-callout--bad" role="alert" data-testid="auto-plan-error">{{ planError }}</p>

    <div v-if="plan && state === 'planned'" class="ap__result" data-testid="auto-plan-result" aria-live="polite">
      <div class="ap__figures">
        <KeyFigure :label="t('planning.auto.sites')" :value="plan.selected.length" :note="t('planning.notMinimum')" size="md" />
        <KeyFigure :label="t('planning.coverage')" :value="pct(plan.coverage_after.at(-1))" unit="%" :note="t('planning.targetOf', { target: pct(plan.target, 0) })" size="md" />
      </div>
      <p class="ap__line">
        <span class="ap__quiet">{{ t('planning.auto.selected') }}:</span>
        <bdi dir="ltr" class="ap__ids" data-testid="auto-plan-selected">{{ plan.selected.join(', ') || '—' }}</bdi>
      </p>
      <p class="ap__line ap__curve">
        <span class="ap__quiet">{{ t('planning.auto.coverageAfter') }}:</span>
        <bdi v-for="(c, i) in plan.coverage_after" :key="i" dir="ltr" class="num ap__step"><span class="ap__quiet">{{ i + 1 }}:</span> {{ pct(c) }} %</bdi>
      </p>
      <p class="ap__line">
        <span class="at-tag" :class="plan.target_reached ? 'at-tag--ok' : 'at-tag--warn'">{{ plan.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached') }}</span>
        <template v-if="plan.stopped_because !== 'target reached'">
          <bdi :dir="ui.lang === 'ar' && plan.stopped_because_ar !== plan.stopped_because ? 'auto' : 'ltr'" class="ap__reason">{{ reason(plan) }}</bdi>
        </template>
      </p>
      <p v-if="plan.degrading_additions.length" class="at-note at-note--warn">{{ t('planning.auto.degrading', { n: plan.degrading_additions.length }) }}</p>
      <p v-if="plan.pruned?.length" class="at-note" data-testid="auto-plan-pruned">
        {{ t('planning.auto.pruned', { n: plan.pruned.length }) }}
        <bdi dir="ltr" class="ap__ids">{{ plan.pruned.map((x) => String(x.candidate)).join(', ') }}</bdi>
      </p>
      <details class="ap__details">
        <summary>{{ t('planning.auto.steps', { n: plan.steps.length }) }}</summary>
        <div class="ap__scroll">
          <table class="at-table at-table--compact">
            <thead>
              <tr>
                <th scope="col" class="num">{{ t('planning.steps.step') }}</th>
                <th scope="col" class="num">{{ t('planning.steps.before') }} <span class="ap__unit">%</span></th>
                <th scope="col">{{ t('planning.auto.withEach') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in plan.steps" :key="Number(s.step)">
                <td class="num">{{ s.step }}</td>
                <td class="num"><bdi dir="ltr">{{ pct(Number(s.before)) ?? '—' }}</bdi></td>
                <td>
                  <span v-for="(v, sid) in (s.coverage_with as Record<string, number>)" :key="sid" class="ap__with" :class="{ 'ap__with--on': (plan.added?.length ? plan.added : plan.selected)[Number(s.step) - 1] === sid }">
                    <bdi dir="ltr">{{ sid }} {{ pct(v) }} %</bdi>
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
      <div class="ap__keep">
        <ExplainedAction v-slot="{ disabled: off }" :reason="keepReason">
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="off" data-testid="auto-plan-keep" @click="keep">{{ t('planning.auto.keep') }}</button>
        </ExplainedAction>
        <span class="at-note">{{ t('planning.auto.keepNote') }}</span>
      </div>
      <p class="at-note">{{ t('planning.auto.label') }}</p>
    </div>
  </section>
</template>

<style scoped>
.ap {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-inline-size: 0;
  font-size: 0.8125rem;
}
.ap__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.ap__title {
  font-size: 0.8125rem;
  font-weight: 600;
}
.ap__run {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
}
.ap__target {
  inline-size: 9rem;
}
.ap__spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-on-primary), 0.35);
  border-block-start-color: rgb(var(--v-theme-on-primary));
}
.ap__result {
  display: grid;
  gap: 8px;
  padding-block-start: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.ap__figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 10px 16px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.ap__line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  line-height: 1.5;
}
.ap__quiet {
  color: rgb(var(--v-theme-ink-3));
}
.ap__ids {
  font-weight: 600;
}
.ap__reason {
  min-inline-size: 0;
  overflow-wrap: anywhere;
  color: rgb(var(--v-theme-ink-2));
}
.ap__details summary {
  cursor: pointer;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.ap__scroll {
  margin-block-start: 6px;
  overflow-x: auto;
}
.ap__unit {
  font-weight: 500;
}
.ap__with {
  display: inline-block;
  margin-inline-end: 10px;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink-2));
}
.ap__with--on {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ap__keep {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
</style>
