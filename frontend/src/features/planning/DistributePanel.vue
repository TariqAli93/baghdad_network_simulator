<script setup lang="ts">
/**
 * "Distribute stations" for a Studio design (spec v2.1 §5.1 steps 2-3; bns.app.distribution through POST
 * /planning/distribute and /planning/candidates). The carrier's cell radius R comes from the TR 38.901 path loss
 * (UMa or UMi, LOS or NLOS) and the configured radio values; a hexagonal grid sqrt(3) R apart is snapped to the
 * nearest free eligible roofs (site rule: never a monument, memorial or artwork). Nothing is traced or saved: "Add"
 * emits the new stations (bns.app.workspace.Station records) for the parent to add as ONE edit, so a single undo
 * removes them all. The candidate pool shows the Poisson-disk thinning of the eligible roofs against the 20-40 target.
 * A suggestion to edit, not an optimised or minimal set. Answers for an older design are ignored. It fills the width
 * of the sheet it sits in.
 *
 *   <DistributePanel :config="design" :carrier="carrierId" @add="(stations) => …" @preview="(points) => …" />
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { candidatePool, distributeStations } from '@/api/generated/analysis/analysis'
import type { CandidatePool, DistributionOut } from '@/api/generated/model'
import EngField from '@/components/EngField.vue'
import ExplainedAction from '@/components/ExplainedAction.vue'
import KeyFigure from '@/components/KeyFigure.vue'
import Qty from '@/components/Qty.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import { distributionSummary, stationsToAdd, type PreviewPoint } from '@/features/planning/distribute'
import { designSignature } from '@/features/planning/reevaluate'
import { errorMessage } from '@/lib/format'

/** disabledReason: why the design cannot be distributed now (no experiment open, no carrier shown); shown to the user */
const props = withDefaults(defineProps<{ config: Record<string, unknown> | null; carrier: string | null; disabled?: boolean; disabledReason?: string | null }>(), {
  disabled: false,
  disabledReason: null,
})
const blocked = computed(() => props.disabled || !!props.disabledReason)
// needCarrier: no carrier is chosen yet; the host opens the stage where one is chosen
const emit = defineEmits<{ add: [stations: Record<string, unknown>[]]; preview: [points: PreviewPoint[]]; needCarrier: [] }>()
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
const modelOptions = [
  { value: 'UMa' as const, label: 'UMa', ltr: true },
  { value: 'UMi' as const, label: 'UMi', ltr: true },
]
const losOptions = [
  { value: false, label: 'NLOS', ltr: true },
  { value: true, label: 'LOS', ltr: true },
]
const addReason = computed(() => props.disabledReason || (props.disabled ? t('planning.auto.busy') : null) || (summary.value && !summary.value.added ? t('planning.distribute.noneToAdd') : null))
const poolReason = computed(() => (!props.config ? t('planning.distribute.noDesign') : spacingOk.value ? null : t('planning.distribute.spacingRange')))
function setSpacing(v: number | string): void {
  if (typeof v === 'number') spacing.value = v
}
</script>

<template>
  <section class="dp" data-testid="distribute" :aria-label="t('planning.distribute.title')">
    <header class="dp__head">
      <h3 class="dp__title">{{ t('planning.distribute.title') }}</h3>
      <span class="at-tag at-tag--warn">{{ t('planning.distribute.approxTag') }}</span>
    </header>
    <p class="at-note">{{ t('planning.distribute.note') }}</p>
    <StateBlock v-if="!config || !carrier" kind="empty" :title="t('planning.distribute.noDesign')" compact>
      <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="distribute-go-carriers" @click="emit('needCarrier')">{{ t('planning.distribute.goCarriers') }}</button>
    </StateBlock>
    <template v-else>
      <div class="dp__choice">
        <span class="dp__label">{{ t('planning.distribute.model') }}</span>
        <div class="dp__segs">
          <Segmented v-model="model" :options="modelOptions" :label="t('planning.distribute.model')" size="sm" testid="distribute-model" />
          <Segmented v-model="los" :options="losOptions" :label="t('planning.distribute.los')" size="sm" testid="distribute-los" />
        </div>
      </div>
      <p class="at-note">{{ t('planning.distribute.losNote') }}</p>
      <div>
        <ExplainedAction v-slot="{ disabled: off }" :reason="disabledReason || (disabled ? t('planning.auto.busy') : null)">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="off || blocked || busy" :aria-busy="busy" data-testid="distribute-run" @click="run">
            <span v-if="busy" class="dp__spin at-spin" aria-hidden="true" />{{ t('planning.distribute.run') }}
          </button>
        </ExplainedAction>
      </div>
      <p v-if="error" class="at-callout at-callout--bad" role="alert" data-testid="distribute-error">{{ t('planning.distribute.failed', { message: error }) }}</p>

      <div v-if="result && summary" class="dp__result" data-testid="distribute-result" aria-live="polite">
        <div class="dp__figures">
          <KeyFigure :label="t('planning.distribute.addedShort')" :value="summary.added" size="md" />
          <KeyFigure :label="t('planning.distribute.radius')" :value="f0(summary.radiusM)" unit="m" size="md" :note="`${radius.model} ${radius.los ? 'LOS' : 'NLOS'}`" />
        </div>
        <dl class="at-rows dp__rows">
          <div><dt>{{ t('planning.distribute.spacing') }}</dt><dd><Qty :value="f0(summary.spacingM)" unit="m" /></dd></div>
          <div><dt>{{ t('planning.distribute.budget') }}</dt><dd><Qty :value="f1(radius.max_path_loss_db)" unit="dB" /></dd></div>
          <div><dt>{{ t('planning.distribute.hbs') }}</dt><dd><Qty :value="f0(radius.h_bs_m)" unit="m" /></dd></div>
        </dl>
        <p v-if="summary.limited" class="at-note at-note--warn">{{ t('planning.distribute.limited', { reason: summary.limited }) }}</p>
        <p class="dp__added" data-testid="distribute-added">{{ t('planning.distribute.added', { n: summary.added }) }}</p>
        <p v-if="summary.unplacedInside" class="at-note at-note--warn">{{ t('planning.distribute.unplacedInside', { n: summary.unplacedInside }) }}</p>
        <p v-if="summary.unplacedOutside" class="at-note">{{ t('planning.distribute.unplacedOutside', { n: summary.unplacedOutside }) }}</p>
        <div class="dp__row">
          <ExplainedAction v-slot="{ disabled: off }" :reason="addReason">
            <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="off" data-testid="distribute-add" @click="add">{{ t('planning.distribute.add', { n: summary.added }) }}</button>
          </ExplainedAction>
          <span class="at-note">{{ t('planning.distribute.addNote') }}</span>
        </div>
      </div>

      <div class="dp__pool">
        <h4 class="dp__sub">{{ t('planning.distribute.pool') }}</h4>
        <div class="dp__row dp__row--end">
          <EngField :model-value="spacing" :label="t('planning.distribute.spacingInput')" unit="m" :step="5" :error="spacingOk ? null : t('planning.distribute.spacingRange')" testid="distribute-spacing" class="dp__spacing" @update:model-value="setSpacing" />
          <ExplainedAction v-slot="{ disabled: off }" :reason="poolReason">
            <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="off || poolBusy" :aria-busy="poolBusy" data-testid="distribute-pool" @click="count">
              <span v-if="poolBusy" class="dp__spin dp__spin--ink at-spin" aria-hidden="true" />{{ t('planning.distribute.poolRun') }}
            </button>
          </ExplainedAction>
        </div>
        <p v-if="poolError" class="at-callout at-callout--bad" role="alert">{{ t('planning.distribute.failed', { message: poolError }) }}</p>
        <template v-if="pool">
          <p class="dp__added" data-testid="distribute-pool-count" :data-in-range="pool.in_range">{{ t('planning.distribute.poolCount', { count: pool.count, eligible: pool.eligible }) }}</p>
          <p class="dp__range" :class="pool.in_range ? 'dp__ok' : 'dp__warn'">
            {{ t(pool.in_range ? 'planning.distribute.inRange' : 'planning.distribute.outRange', { min: pool.target_range[0], max: pool.target_range[1] }) }}
          </p>
          <p class="at-note">{{ t('planning.distribute.ruleSpacing', { m: pool.rule_spacing_m }) }}</p>
        </template>
      </div>
    </template>
  </section>
</template>

<style scoped>
.dp {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-inline-size: 0;
  font-size: 0.8125rem;
}
.dp__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.dp__title {
  font-size: 0.8125rem;
  font-weight: 600;
}
.dp__choice {
  display: grid;
  gap: 4px;
}
.dp__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.dp__segs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.dp__spin {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  border: 2px solid rgba(var(--v-theme-on-primary), 0.35);
  border-block-start-color: rgb(var(--v-theme-on-primary));
}
.dp__spin--ink {
  border-color: rgba(var(--v-theme-ink-3), 0.35);
  border-block-start-color: rgb(var(--v-theme-ink));
}
.dp__result {
  display: grid;
  gap: 8px;
  padding-block-start: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.dp__figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(110px, 1fr));
  gap: 10px 16px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
}
.dp__rows > div {
  grid-template-columns: minmax(110px, 50%) minmax(0, 1fr);
}
.dp__added {
  font-weight: 600;
}
.dp__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.dp__row--end {
  align-items: flex-end;
}
.dp__spacing {
  inline-size: 10rem;
}
.dp__pool {
  display: grid;
  gap: 8px;
  padding-block-start: 10px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.dp__sub {
  font-size: 0.8125rem;
  font-weight: 600;
}
.dp__range {
  font-size: 0.75rem;
}
.dp__ok {
  color: rgb(var(--v-theme-success));
}
.dp__warn {
  color: rgb(var(--v-theme-warning));
}
</style>
