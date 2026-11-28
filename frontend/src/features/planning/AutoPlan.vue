<script setup lang="ts">
/**
 * Automatic planning of a Studio design from the path-gain cache (the legacy workspace's "Automatic planning (more
 * than one transmitter): target, greedy from the cache, keep plan"). The backend runs the workspace's interference-
 * aware SINR greedy over every station of the design (bns.app.planning.plan_design) on the cached traces only: when a
 * trace is missing it refuses with the count, nothing is traced here. The result is a heuristic over these stations,
 * never a minimum site count. "Keep plan" emits a KeptPlan whose `patch` changes only the planned carrier's on/off on
 * the stations that transmit it (bns.app.planning.plan_patch); the parent (the Studio) applies it to the design as it
 * is then (applyKeptPlan, POST /planning/auto/apply), so edits made after the plan are kept. Answers that arrive for
 * an older design are ignored. Nothing is saved by this component.
 *
 *   <AutoPlan :config="design" :carrier="carrierId" @keep="(plan) => …" />
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { autoPlanDesign, getAutoPlanStatus } from '@/api/generated/analysis/analysis'
import type { AutoPlan } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Qty from '@/components/Qty.vue'
import { autoPlanState, designSignature, inRange, keptPlan, type KeptPlan } from '@/features/planning/reevaluate'
import { useUiStore } from '@/stores/ui'

const props = withDefaults(defineProps<{ config: Record<string, unknown> | null; carrier: string | null; disabled?: boolean }>(), { disabled: false })
const emit = defineEmits<{ keep: [plan: KeptPlan] }>()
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
    planError.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)
    void status.refetch()
  } finally {
    planning.value = false
  }
}

function keep(): void {
  if (plan.value && planKey.value === designKey.value) emit('keep', keptPlan(plan.value))
}

const state = computed(() => autoPlanState(status.data.value, plan.value, status.error.value))
const pct = (v: number | null | undefined, d = 1) => (v == null ? null : (v * 100).toFixed(d))
const reason = (p: AutoPlan) => (ui.lang === 'ar' ? (p.stopped_because_ar ?? p.stopped_because) : p.stopped_because)
const statusError = computed(() => {
  const e = status.error.value
  return e ? (e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : String(e)) : null
})
</script>

<template>
  <section class="tw:grid tw:gap-2 tw:text-xs" data-testid="auto-plan" :data-state="state" :aria-label="t('planning.auto.title')">
    <header class="tw:flex tw:items-baseline tw:justify-between tw:gap-2">
      <h3 class="tw:font-semibold tw:text-ink">{{ t('planning.auto.title') }}</h3>
      <span class="tw:text-2xs tw:text-ink-3">{{ t('planning.auto.fromCache') }}</span>
    </header>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.auto.heuristic') }}</p>

    <p v-if="!config || !carrier" class="tw:text-ink-3">{{ t('planning.auto.noDesign') }}</p>
    <p v-else-if="state === 'loading'" class="tw:text-ink-3" role="status">{{ t('common.loading') }}</p>
    <p v-else-if="state === 'error'" class="tw:text-bad" role="alert">{{ t('planning.auto.statusFailed', { message: statusError }) }}</p>
    <p v-else-if="state === 'unavailable'" class="tw:text-ink-2" data-testid="auto-plan-unavailable">{{ t('planning.auto.needsTwo') }}</p>
    <p v-else-if="state === 'missing'" class="tw:rounded-control tw:border tw:border-warn/40 tw:bg-warn/5 tw:px-2 tw:py-1.5 tw:text-ink" role="status" data-testid="auto-plan-missing">
      {{ t('planning.auto.missing', { missing: status.data.value!.missing, jobs: status.data.value!.jobs }) }}
    </p>

    <template v-if="state === 'ready' || state === 'planned'">
      <div class="tw:flex tw:flex-wrap tw:items-end tw:gap-2">
        <v-text-field
          v-model.number="target"
          type="number"
          :step="0.01"
          :min="range?.[0]"
          :max="range?.[1]"
          density="compact"
          hide-details="auto"
          :label="t('planning.auto.target')"
          :error-messages="targetOk ? [] : [t('planning.auto.targetRange', { min: range?.[0] ?? '—', max: range?.[1] ?? '—' })]"
          class="tw:max-w-[9rem]"
          dir="ltr"
          data-testid="auto-plan-target"
          :disabled="disabled"
        />
        <v-btn size="small" color="primary" variant="flat" :loading="planning" :disabled="disabled || !targetOk" data-testid="auto-plan-run" @click="run">
          {{ t('planning.auto.run') }}
        </v-btn>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">
        {{ t('planning.auto.candidates', { n: status.data.value!.candidates.length }) }} ·
        {{ t('planning.auto.cached', { n: status.data.value!.cached }) }}
        <template v-if="status.data.value!.baseline_target != null"> · {{ t('planning.auto.baselineTarget') }} <Qty :value="pct(status.data.value!.baseline_target, 0)" unit="%" /></template>
      </p>
    </template>
    <p v-if="planError" class="tw:text-bad" role="alert" data-testid="auto-plan-error">{{ planError }}</p>

    <div v-if="plan && state === 'planned'" class="tw:grid tw:gap-1.5 tw:border-t tw:border-line tw:pt-2" data-testid="auto-plan-result">
      <p>
        <span class="tw:text-ink-3">{{ t('planning.auto.selected') }}:</span>
        <bdi dir="ltr" class="mono tw:ms-1" data-testid="auto-plan-selected">{{ plan.selected.join(', ') || '—' }}</bdi>
      </p>
      <p class="tw:flex tw:flex-wrap tw:items-center tw:gap-x-2">
        <span class="tw:text-ink-3">{{ t('planning.auto.coverageAfter') }}:</span>
        <span v-for="(c, i) in plan.coverage_after" :key="i" class="tw:inline-flex tw:items-center tw:gap-0.5"><span class="num tw:text-ink-3">{{ i + 1 }}:</span><Qty :value="pct(c)" unit="%" /></span>
      </p>
      <p :class="plan.target_reached ? 'tw:text-ok' : 'tw:text-warn'">
        {{ plan.target_reached ? t('planning.auto.reached') : t('planning.auto.notReached') }}
        <template v-if="plan.stopped_because !== 'target reached'">
          · <bdi :dir="ui.lang === 'ar' && plan.stopped_because_ar !== plan.stopped_because ? 'rtl' : 'ltr'">{{ reason(plan) }}</bdi>
        </template>
      </p>
      <p v-if="plan.degrading_additions.length" class="tw:text-2xs tw:text-warn">{{ t('planning.auto.degrading', { n: plan.degrading_additions.length }) }}</p>
      <details class="tw:text-2xs">
        <summary class="tw:cursor-pointer tw:text-ink-2">{{ t('planning.auto.steps', { n: plan.steps.length }) }}</summary>
        <table class="tw:mt-1 tw:w-full">
          <thead>
            <tr class="tw:text-ink-3">
              <th class="tw:text-start tw:font-medium">{{ t('planning.steps.step') }}</th>
              <th class="tw:text-end tw:font-medium">{{ t('planning.steps.before') }}</th>
              <th class="tw:text-start tw:font-medium tw:ps-2">{{ t('planning.auto.withEach') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in plan.steps" :key="Number(s.step)">
              <td class="num">{{ s.step }}</td>
              <td class="tw:text-end"><Qty :value="pct(Number(s.before))" unit="%" /></td>
              <td class="tw:ps-2">
                <span v-for="(v, sid) in (s.coverage_with as Record<string, number>)" :key="sid" class="tw:me-2 tw:inline-flex tw:gap-0.5" :class="{ 'tw:font-semibold': plan.selected[Number(s.step) - 1] === sid }">
                  <bdi dir="ltr" class="mono">{{ sid }}</bdi><Qty :value="pct(v)" unit="%" />
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </details>
      <div class="tw:flex tw:items-center tw:gap-2">
        <v-btn size="small" variant="outlined" :disabled="disabled || !plan.selected.length" data-testid="auto-plan-keep" @click="keep">{{ t('planning.auto.keep') }}</v-btn>
        <span class="tw:text-2xs tw:text-ink-3">{{ t('planning.auto.keepNote') }}</span>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.auto.label') }}</p>
    </div>
  </section>
</template>
