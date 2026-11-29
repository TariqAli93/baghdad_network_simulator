<script setup lang="ts">
/**
 * "Distribute stations" for a Studio design (spec v2.1 §5.1 steps 2-3; bns.app.distribution through POST
 * /planning/distribute and /planning/candidates). The carrier's cell radius R comes from the TR 38.901 path loss
 * (UMa or UMi, LOS or NLOS) and the configured radio values; a hexagonal grid sqrt(3) R apart is snapped to the
 * nearest free eligible roofs (site rule: never a monument, memorial or artwork). Nothing is traced or saved: "Add"
 * emits the new stations (bns.app.workspace.Station records) for the parent to add as ONE edit, so a single undo
 * removes them all. The candidate pool shows the Poisson-disk thinning of the eligible roofs against the 20-40 target.
 * A suggestion to edit, not an optimised or minimal set. Answers for an older design are ignored.
 *
 *   <DistributePanel :config="design" :carrier="carrierId" @add="(stations) => …" @preview="(points) => …" />
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { candidatePool, distributeStations } from '@/api/generated/analysis/analysis'
import type { CandidatePool, DistributionOut } from '@/api/generated/model'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Qty from '@/components/Qty.vue'
import { distributionSummary, stationsToAdd, type PreviewPoint } from '@/features/planning/distribute'
import { designSignature } from '@/features/planning/reevaluate'
import { errorMessage } from '@/lib/format'

/** disabledReason: why the design cannot be distributed now (no experiment open, no carrier shown); shown to the user */
const props = withDefaults(defineProps<{ config: Record<string, unknown> | null; carrier: string | null; disabled?: boolean; disabledReason?: string | null }>(), {
  disabled: false,
  disabledReason: null,
})
const blocked = computed(() => props.disabled || !!props.disabledReason)
const emit = defineEmits<{ add: [stations: Record<string, unknown>[]]; preview: [points: PreviewPoint[]] }>()
const { t } = useI18n()

const model = ref<'UMa' | 'UMi'>('UMa')
const los = ref(false)
const designKey = computed(() => designSignature(props.config, props.carrier))
const result = ref<DistributionOut | null>(null)
const resultKey = ref<string | null>(null)
const busy = ref(false)
const error = ref<string | null>(null)

const spacing = ref<number | null>(null)
const pool = ref<CandidatePool | null>(null)
const poolBusy = ref(false)
const poolError = ref<string | null>(null)

watch(designKey, () => {
  result.value = null
  resultKey.value = null
  error.value = null
  pool.value = null
  poolError.value = null
  emit('preview', [])
})
watch([model, los], () => {
  result.value = null
  emit('preview', [])
})

const message = (e: unknown) => errorMessage(e, t('common.offline'))

async function run(): Promise<void> {
  if (!props.config || !props.carrier) return
  const key = designKey.value
  busy.value = true
  error.value = null
  try {
    const answer = await distributeStations({ config: props.config, carrier: props.carrier, model: model.value, los: los.value })
    if (designKey.value !== key) return
    result.value = answer
    resultKey.value = key
    emit('preview', previewOf(answer))
  } catch (e) {
    if (designKey.value !== key) return
    result.value = null
    error.value = message(e)
  } finally {
    busy.value = false
  }
}

function previewOf(d: DistributionOut): PreviewPoint[] {
  const stations = (d.positions ?? []).map((p) => {
    const r = p as Record<string, unknown>
    return { lon: Number(r.lon), lat: Number(r.lat), kind: 'station' as const, id: typeof r.station_id === 'string' ? r.station_id : null }
  })
  const open = (d.points ?? [])
    .map((p) => p as Record<string, unknown>)
    .filter((p) => p.station_id == null && p.inside_area === true)
    .map((p) => ({ lon: Number(p.lon), lat: Number(p.lat), kind: 'unplaced' as const, id: null }))
  return [...stations, ...open].filter((p) => Number.isFinite(p.lon) && Number.isFinite(p.lat))
}

function add(): void {
  if (result.value && resultKey.value === designKey.value && result.value.added > 0) {
    emit('add', stationsToAdd(result.value))
    result.value = null
    emit('preview', [])
  }
}

async function count(): Promise<void> {
  if (!props.config) return
  const key = designKey.value
  poolBusy.value = true
  poolError.value = null
  try {
    const answer = await candidatePool({ config: props.config, min_spacing_m: spacing.value })
    if (designKey.value !== key) return
    pool.value = answer
    if (spacing.value === null) spacing.value = answer.min_spacing_m
    emit(
      'preview',
      answer.candidates.map((c) => {
        const r = c as Record<string, unknown>
        return { lon: Number(r.lon), lat: Number(r.lat), kind: 'candidate' as const, id: typeof r.candidate_id === 'string' ? r.candidate_id : null }
      }),
    )
  } catch (e) {
    if (designKey.value !== key) return
    pool.value = null
    poolError.value = message(e)
  } finally {
    poolBusy.value = false
  }
}

const summary = computed(() => (result.value ? distributionSummary(result.value) : null))
const radius = computed(() => (result.value?.radius ?? {}) as Record<string, unknown>)
const spacingOk = computed(() => spacing.value === null || (Number.isFinite(spacing.value) && spacing.value >= 1 && spacing.value <= 2000))
const f0 = (v: unknown) => (typeof v === 'number' ? v.toFixed(0) : null)
const f1 = (v: unknown) => (typeof v === 'number' ? v.toFixed(1) : null)
</script>

<template>
  <section class="tw:grid tw:gap-2 tw:text-xs" data-testid="distribute" :aria-label="t('planning.distribute.title')">
    <header>
      <h3 class="tw:font-semibold tw:text-ink">{{ t('planning.distribute.title') }}</h3>
    </header>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.distribute.note') }}</p>
    <p v-if="!config || !carrier" class="tw:text-ink-3">{{ t('planning.distribute.noDesign') }}</p>
    <template v-else>
      <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <span class="tw:text-ink-3">{{ t('planning.distribute.model') }}</span>
        <div class="seg" role="radiogroup" :aria-label="t('planning.distribute.model')">
          <button v-for="m in ['UMa', 'UMi'] as const" :key="m" type="button" role="radio" :aria-checked="model === m" class="seg__btn" :class="{ 'seg__btn--on': model === m }" :data-testid="`distribute-model-${m}`" @click="model = m">{{ m }}</button>
        </div>
        <div class="seg" role="radiogroup" aria-label="LOS">
          <button v-for="v in [false, true]" :key="String(v)" type="button" role="radio" :aria-checked="los === v" class="seg__btn" :class="{ 'seg__btn--on': los === v }" :data-testid="`distribute-los-${v}`" @click="los = v">{{ v ? 'LOS' : 'NLOS' }}</button>
        </div>
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.distribute.losNote') }}</p>
      <div>
        <ExplainedAction :reason="disabledReason">
          <v-btn size="small" color="primary" variant="flat" :loading="busy" :disabled="blocked" data-testid="distribute-run" @click="run">{{ t('planning.distribute.run') }}</v-btn>
        </ExplainedAction>
      </div>
      <p v-if="error" class="tw:text-bad" role="alert" data-testid="distribute-error">{{ t('planning.distribute.failed', { message: error }) }}</p>

      <div v-if="result && summary" class="tw:grid tw:gap-1 tw:border-t tw:border-line tw:pt-2" data-testid="distribute-result">
        <dl class="tw:grid tw:grid-cols-[auto_1fr] tw:gap-x-3 tw:gap-y-0.5">
          <dt class="tw:text-ink-3">{{ t('planning.distribute.radius') }}</dt><dd><Qty :value="f0(summary.radiusM)" unit="m" /> <bdi dir="ltr" class="tw:text-ink-3">({{ radius.model }} {{ radius.los ? 'LOS' : 'NLOS' }})</bdi></dd>
          <dt class="tw:text-ink-3">{{ t('planning.distribute.spacing') }}</dt><dd><Qty :value="f0(summary.spacingM)" unit="m" /></dd>
          <dt class="tw:text-ink-3">{{ t('planning.distribute.budget') }}</dt><dd><Qty :value="f1(radius.max_path_loss_db)" unit="dB" /></dd>
          <dt class="tw:text-ink-3">{{ t('planning.distribute.hbs') }}</dt><dd><Qty :value="f0(radius.h_bs_m)" unit="m" /></dd>
        </dl>
        <p v-if="summary.limited" class="tw:text-2xs tw:text-warn">{{ t('planning.distribute.limited', { reason: summary.limited }) }}</p>
        <p data-testid="distribute-added">{{ t('planning.distribute.added', { n: summary.added }) }}</p>
        <p v-if="summary.unplacedInside" class="tw:text-2xs tw:text-warn">{{ t('planning.distribute.unplacedInside', { n: summary.unplacedInside }) }}</p>
        <p v-if="summary.unplacedOutside" class="tw:text-2xs tw:text-ink-3">{{ t('planning.distribute.unplacedOutside', { n: summary.unplacedOutside }) }}</p>
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
          <v-btn size="small" variant="outlined" :disabled="blocked || !summary.added" data-testid="distribute-add" @click="add">{{ t('planning.distribute.add', { n: summary.added }) }}</v-btn>
          <span class="tw:text-2xs tw:text-ink-3">{{ t('planning.distribute.addNote') }}</span>
        </div>
      </div>

      <div class="tw:grid tw:gap-1.5 tw:border-t tw:border-line tw:pt-2">
        <h4 class="tw:font-semibold tw:text-ink-2">{{ t('planning.distribute.pool') }}</h4>
        <div class="tw:flex tw:flex-wrap tw:items-end tw:gap-2">
          <v-text-field
            v-model.number="spacing"
            type="number"
            density="compact"
            hide-details="auto"
            :label="t('planning.distribute.spacingInput')"
            :error-messages="spacingOk ? [] : [t('planning.genetic.range')]"
            class="tw:max-w-[9rem]"
            dir="ltr"
            data-testid="distribute-spacing"
          />
          <v-btn size="small" variant="outlined" :loading="poolBusy" :disabled="!spacingOk" data-testid="distribute-pool" @click="count">{{ t('planning.distribute.poolRun') }}</v-btn>
        </div>
        <p v-if="poolError" class="tw:text-bad" role="alert">{{ t('planning.distribute.failed', { message: poolError }) }}</p>
        <template v-if="pool">
          <p data-testid="distribute-pool-count" :data-in-range="pool.in_range">{{ t('planning.distribute.poolCount', { count: pool.count, eligible: pool.eligible }) }}</p>
          <p :class="pool.in_range ? 'tw:text-ok' : 'tw:text-warn'">
            {{ t(pool.in_range ? 'planning.distribute.inRange' : 'planning.distribute.outRange', { min: pool.target_range[0], max: pool.target_range[1] }) }}
          </p>
          <p class="tw:text-2xs tw:text-ink-3">{{ t('planning.distribute.ruleSpacing', { m: pool.rule_spacing_m }) }}</p>
        </template>
      </div>
    </template>
  </section>
</template>

<style scoped>
.seg {
  display: inline-flex;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 4px;
  overflow: hidden;
}
.seg__btn {
  padding: 2px 8px;
  color: rgb(var(--v-theme-ink-2));
}
.seg__btn--on {
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
}
</style>
