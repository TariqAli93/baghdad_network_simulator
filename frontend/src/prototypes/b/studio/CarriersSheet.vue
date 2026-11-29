<script setup lang="ts">
/**
 * Stage 3, Carriers: the experiment's carriers, each a row (on/off for the experiment, scenario colour, frequency and
 * bandwidth, shown on the map or not) that expands to its full properties: generation, status (candidate 6G,
 * assumed for Iraq), gas loss as recorded, which stations transmit on it (the core's rule), its traces, the backend's
 * warnings, and the frequency / bandwidth edit (bns.app.carriers through the backend, which refuses what the models
 * do not cover). Adding a carrier from a preset and equal bandwidth for all are below the list.
 */
import { ChevronDown, Eye, Plus, Trash2 } from '@lucide/vue'
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { editCarriers } from '@/api/generated/experiments/experiments'
import type { CarrierEditInOp } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import { issueText } from '@/features/studio/issues'
import { clone, useStudioStore, type CarrierRecord, type StationRecord } from '@/features/studio/store'

import EngField from '../ui/EngField.vue'
import IssueList from '../ui/Issues.vue'
import StateBlock from '../ui/StateBlock.vue'
import Toggle from '../ui/Toggle.vue'

const { t, te } = useI18n()
const studio = useStudioStore()
const d = useStudioData()
const design = useDesign()
const busy = ref(false)
const error = ref<string | null>(null)
const open = reactive(new Set<string>())
const edits = reactive<Record<string, { f: number | null; b: number | null }>>({})
const adding = reactive({ preset: 'nr_3500', f: 3.55 as number | null, b: 100 as number | null })
const equal = ref<number | null>(100)

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const techById = computed(() => new Map((d.technologies.data.value ?? []).map((x) => [x.id, x])))
const presets = computed(() => d.technologies.data.value ?? [])
const g = (hz: number) => Number((hz / 1e9).toFixed(4))
const m = (hz: number) => Number((hz / 1e6).toFixed(3))
const derived = (id: string) => design.validation.value?.carriers.find((c) => c.carrier_id === id) ?? null
const traces = (id: string) => design.traces.value?.carriers.find((c) => c.carrier_id === id) ?? null

function toggleOpen(id: string): void {
  if (open.has(id)) open.delete(id)
  else {
    open.add(id)
    const c = d.carriers.value.find((x) => x.id === id)
    if (c) edits[id] = { f: g(c.frequency_hz), b: m(c.bandwidth_hz) }
  }
}

async function run(op: CarrierEditInOp, extra: Record<string, unknown>): Promise<void> {
  const config = studio.config
  if (!config) return
  busy.value = true
  error.value = null
  try {
    const out = await editCarriers({ config: clone(config) as never, op, ...extra })
    studio.edit((draft) => {
      draft.carriers = out.carriers as unknown as CarrierRecord[]
      draft.stations = out.stations as unknown as StationRecord[]
    })
  } catch (e) {
    error.value = e instanceof ApiError ? issueText(t, te, { code: e.code, message: e.message, station: null, carrier: String(e.details.id ?? ''), values: e.details }) : String(e)
  } finally {
    busy.value = false
  }
}

function toggle(c: CarrierRecord, on: boolean): void {
  studio.edit((draft) => {
    const row = draft.carriers.find((x) => x.id === c.id)
    if (row) row.selected = on
  })
}

function status(c: CarrierRecord): { text: string; tone: string } | null {
  if ((design.validation.value?.candidate_6g ?? []).includes(c.id)) return { text: t('studio.carriers.candidate6g'), tone: 'custom' }
  if (techById.value.get(c.preset)?.status === 'assumed') return { text: t('studio.carriers.assumed'), tone: 'warn' }
  return null
}
/** the gas loss as recorded: the quantity is its own left-to-right run (never mixed into an Arabic sentence) */
function gas(c: CarrierRecord): { qty: string | null; text: string } {
  if (!c.custom) return { qty: null, text: t('protoB.carriers.gasPreset') }
  if (c.gas === 'p676') return { qty: `${Number(c.gas_db_per_km ?? 0).toPrecision(3)} dB/km`, text: t('protoB.carriers.gasComputed') }
  if (c.gas === 'omitted') return { qty: null, text: t('studio.carriers.noGas') }
  return { qty: null, text: t('studio.carriers.custom') }
}
</script>

<template>
  <div class="cs" data-testid="b-carriers-sheet">
    <StateBlock v-if="!studio.config" kind="loading" :title="t('common.loading')" compact class="b-inset" />
    <StateBlock v-else-if="!d.carriers.value.length" kind="empty" :title="t('studio.carriers.none')" compact class="b-inset" />
    <ul class="cs__list">
      <li
        v-for="c in d.carriers.value"
        :key="c.id"
        class="car"
        :class="{ 'car--off': c.selected === false, 'car--open': open.has(c.id), 'car--shown': studio.carrier === c.id }"
        :data-carrier="c.id"
      >
        <div class="car__head">
          <Toggle :model-value="c.selected !== false" :label="`${t('studio.carriers.on')}: ${c.label ?? c.id}`" class="car__switch" @update:model-value="(v) => toggle(c, v)" />
          <span class="car__sw" :style="{ background: colors[c.preset] ?? '#888' }" aria-hidden="true" />
          <button type="button" class="car__name" :disabled="c.selected === false" :title="t('protoB.carriers.show')" @click="studio.carrier = c.id">
            <span class="car__label">{{ c.label ?? c.id }}</span>
            <bdi dir="ltr" class="car__qty">{{ g(c.frequency_hz) }}<small>GHz</small> · {{ m(c.bandwidth_hz) }}<small>MHz</small></bdi>
          </button>
          <span v-if="c.custom" class="b-tag b-tag--custom">{{ t('studio.carriers.custom') }}</span>
          <Eye v-if="studio.carrier === c.id" :size="15" class="car__eye" :aria-label="t('protoB.carriers.shown')" />
          <button type="button" class="b-icon" :aria-expanded="open.has(c.id)" :aria-label="t('protoB.carriers.properties', { carrier: c.label ?? c.id })" :data-testid="`b-carrier-expand-${c.id}`" @click="toggleOpen(c.id)">
            <ChevronDown :size="16" class="car__chev" />
          </button>
        </div>

        <div v-if="open.has(c.id)" class="car__body" :data-testid="`b-carrier-props-${c.id}`">
          <dl class="b-rows">
            <div><dt>{{ t('protoB.carriers.id') }}</dt><dd><bdi dir="ltr">{{ c.id }}</bdi></dd></div>
            <div><dt>{{ t('studio.carriers.preset') }}</dt><dd><bdi dir="ltr">{{ techById.get(c.preset)?.label ?? c.preset }}</bdi></dd></div>
            <div v-if="derived(c.id)"><dt>{{ t('protoB.carriers.generation') }}</dt><dd><bdi dir="ltr">{{ derived(c.id)!.generation.toUpperCase() }}</bdi></dd></div>
            <div><dt>{{ t('protoB.carriers.gas') }}</dt><dd><bdi v-if="gas(c).qty" dir="ltr" class="b-num">{{ gas(c).qty }}</bdi><span v-if="gas(c).qty"> · </span>{{ gas(c).text }}</dd></div>
            <div v-if="derived(c.id)">
              <dt>{{ t('protoB.carriers.transmitting') }}</dt>
              <dd>
                <span v-if="!derived(c.id)!.transmitting_stations.length" class="b-note b-note--warn">{{ t('studio.result.noTransmitter') }}</span>
                <span v-else class="car__stations"><bdi v-for="s in derived(c.id)!.transmitting_stations" :key="s" dir="ltr" class="b-chip">{{ s }}</bdi></span>
              </dd>
            </div>
            <div v-if="traces(c.id)">
              <dt>{{ t('protoB.carriers.traces') }}</dt>
              <dd class="b-num">{{ traces(c.id)!.missing ? t('protoB.carriers.tracesMissing', { missing: traces(c.id)!.missing, jobs: traces(c.id)!.jobs }) : t('protoB.carriers.tracesAll', { jobs: traces(c.id)!.jobs }) }}</dd>
            </div>
          </dl>
          <p v-if="status(c)" class="b-callout" :class="`b-callout--${status(c)!.tone}`">{{ status(c)!.text }}</p>
          <p v-if="c.custom" class="b-note">{{ t('studio.carriers.customNote') }}</p>
          <IssueList :warnings="design.warnings.value.filter((w) => w.carrier === c.id)" />
          <form class="car__edit" @submit.prevent="run('customize', { carrier_id: c.id, frequency_hz: (edits[c.id]?.f ?? 0) * 1e9, bandwidth_hz: (edits[c.id]?.b ?? 0) * 1e6 })">
            <EngField :model-value="edits[c.id]?.f ?? null" :label="t('studio.carriers.frequency')" unit="GHz" :step="0.01" @commit="(v) => (edits[c.id] = { f: Number(v), b: edits[c.id]?.b ?? null })" />
            <EngField :model-value="edits[c.id]?.b ?? null" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" @commit="(v) => (edits[c.id] = { f: edits[c.id]?.f ?? null, b: Number(v) })" />
            <button type="submit" class="b-btn b-btn--secondary car__apply" :disabled="busy || (edits[c.id]?.f === g(c.frequency_hz) && edits[c.id]?.b === m(c.bandwidth_hz))">{{ t('studio.carriers.apply') }}</button>
          </form>
          <p class="b-note">{{ t('studio.carriers.traceTag') }} · {{ t('protoB.carriers.editNote') }}</p>
          <button v-if="c.added" type="button" class="b-btn b-btn--danger" :disabled="busy" @click="run('remove', { carrier_id: c.id })"><Trash2 :size="15" />{{ t('studio.carriers.remove') }}</button>
        </div>
      </li>
    </ul>
    <p v-if="error" class="b-note b-note--bad tw:px-4" role="alert" data-testid="b-carrier-error">{{ error }}</p>

    <section class="b-sec">
      <h3 class="b-sec__title">{{ t('studio.carriers.add') }}</h3>
      <p class="b-note">{{ t('studio.carriers.addNote') }}</p>
      <v-menu location="bottom start" max-height="360">
        <template #activator="{ props: menu }">
          <button v-bind="menu" type="button" class="b-select" :aria-label="t('studio.carriers.preset')">
            <span class="b-select__label">{{ t('studio.carriers.preset') }}</span>
            <span class="b-select__value">{{ presets.find((p) => p.id === adding.preset)?.label ?? adding.preset }}</span>
          </button>
        </template>
        <div class="b-pop">
          <v-list density="compact" bg-color="transparent">
            <v-list-item v-for="p in presets" :key="p.id" :active="p.id === adding.preset" @click="adding.preset = p.id">
              <span class="tw:text-sm">{{ p.label }} · <bdi dir="ltr">{{ g(p.frequency_hz) }} GHz</bdi></span>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
      <form class="car__edit" @submit.prevent="run('add', { preset: adding.preset, frequency_hz: (adding.f ?? 0) * 1e9, bandwidth_hz: (adding.b ?? 0) * 1e6 })">
        <EngField :model-value="adding.f" :label="t('studio.carriers.frequency')" unit="GHz" :step="0.01" @commit="(v) => (adding.f = Number(v))" />
        <EngField :model-value="adding.b" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" @commit="(v) => (adding.b = Number(v))" />
        <button type="submit" class="b-btn b-btn--secondary car__apply" :disabled="busy"><Plus :size="15" />{{ t('studio.carriers.addButton') }}</button>
      </form>
    </section>
    <section class="b-sec">
      <h3 class="b-sec__title">{{ t('studio.carriers.equal') }}</h3>
      <form class="car__edit car__edit--two" @submit.prevent="run('equal_bandwidth', { bandwidth_hz: (equal ?? 0) * 1e6 })">
        <EngField :model-value="equal" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" :hint="t('studio.carriers.equalNote')" @commit="(v) => (equal = Number(v))" />
        <button type="submit" class="b-btn b-btn--secondary car__apply" :disabled="busy">{{ t('studio.carriers.equalButton') }}</button>
      </form>
    </section>
  </div>
</template>

<style scoped>
.cs {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
}
.cs__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
  padding: 8px;
}
.car {
  border-radius: 10px;
  transition: background-color 120ms ease-out;
}
.car--open {
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.car__head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 48px;
  padding-inline: 4px 6px;
}
.car__switch {
  flex: none;
}
.car__sw {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  flex: none;
}
.car--off .car__sw {
  opacity: 0.4;
}
.car__name {
  display: grid;
  gap: 1px;
  flex: 1;
  min-inline-size: 0;
  padding: 4px 6px;
  border-radius: 6px;
  text-align: start;
}
.car__name:hover:not(:disabled) {
  background: rgba(var(--v-theme-ink), 0.05);
}
.car__name:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
}
.car__label {
  font-size: 14px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.car--off .car__label {
  color: rgb(var(--v-theme-ink-3));
  font-weight: 500;
}
.car__qty {
  justify-self: start;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-ink-2));
}
.car__qty small {
  font-size: 11px;
  color: rgb(var(--v-theme-ink-3));
  margin-inline-start: 2px;
}
.car__eye {
  flex: none;
  color: rgb(var(--v-theme-ink));
}
.car__chev {
  transition: rotate 150ms ease-out;
}
.car--open .car__chev {
  rotate: 180deg;
}
.car__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding: 4px 14px 14px;
}
.car__stations {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
}
.car__edit {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  align-items: end;
  gap: 8px;
}
.car__edit--two {
  grid-template-columns: 1fr auto;
  align-items: start;
}
.car__edit--two .car__apply {
  margin-block-start: 20px;
}
.car__apply {
  block-size: 34px;
}
@media (prefers-reduced-motion: reduce) {
  .car__chev {
    transition: none;
  }
}
</style>
