<script setup lang="ts">
/**
 * Stage 3, Carriers: the experiment's carriers, each a row (on/off for the experiment, scenario colour, frequency and
 * bandwidth, shown on the map or not) that opens its full properties: preset, generation, status (candidate 6G,
 * assumed for Iraq), gas loss as recorded, the stations that transmit on it (the core's rule), its traces, the
 * backend's warnings (the WRC-27 band check never blocks), and another frequency or bandwidth (bns.app.carriers through
 * the backend, which refuses what the models do not cover). Adding a carrier from a preset, equal bandwidth for all and
 * the reset to the presets follow. Every change is one undoable edit; stations follow renamed or removed carriers.
 */
import { ChevronDown, ChevronsUpDown, Eye, Plus, Trash2 } from '@lucide/vue'
import { computed, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { editCarriers } from '@/api/generated/experiments/experiments'
import type { CarrierEditInOp } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import EngField from '@/components/EngField.vue'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import { useStudioData } from '@/features/studio/data'
import { useDesign } from '@/features/studio/design'
import IssueList from '@/features/studio/IssueList.vue'
import { issueText } from '@/features/studio/issues'
import { clone, useStudioStore, type CarrierRecord, type StationRecord } from '@/features/studio/store'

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

function status(c: CarrierRecord): { text: string; tone: string; testid: string } | null {
  if ((design.validation.value?.candidate_6g ?? []).includes(c.id)) return { text: t('studio.carriers.candidate6g'), tone: 'custom', testid: 'carrier-candidate-6g' }
  if (techById.value.get(c.preset)?.status === 'assumed') return { text: t('studio.carriers.assumed'), tone: 'warn', testid: 'carrier-assumed' }
  return null
}
/** the gas loss as recorded: the quantity is its own left-to-right run (never mixed into an Arabic sentence) */
function gas(c: CarrierRecord): { qty: string | null; text: string } {
  if (!c.custom) return { qty: null, text: t('studio.carriers.gasPreset') }
  if (c.gas === 'p676') return { qty: `${Number(c.gas_db_per_km ?? 0).toPrecision(3)} dB/km`, text: t('studio.carriers.gasComputed') }
  if (c.gas === 'omitted') return { qty: null, text: t('studio.carriers.noGas') }
  return { qty: null, text: t('studio.carriers.custom') }
}
const wrc27 = (id: string) => design.warnings.value.filter((w) => w.carrier === id && w.code === 'carrier_outside_wrc27')
const otherWarnings = (id: string) => design.warnings.value.filter((w) => w.carrier === id && w.code !== 'carrier_outside_wrc27')
</script>

<template>
  <div class="cs" data-testid="carriers-panel">
    <StateBlock v-if="!studio.config" kind="loading" :title="t('common.loading')" compact class="cs__state" />
    <StateBlock v-else-if="!d.carriers.value.length" kind="empty" :title="t('studio.carriers.none')" compact class="cs__state" />
    <ul class="cs__list">
      <li
        v-for="c in d.carriers.value"
        :key="c.id"
        class="car"
        :class="{ 'car--off': c.selected === false, 'car--open': open.has(c.id), 'car--shown': studio.carrier === c.id }"
        :data-carrier="c.id"
      >
        <div class="car__head">
          <Toggle :model-value="c.selected !== false" :label="`${t('studio.carriers.on')}: ${c.label ?? c.id}`" :testid="`carrier-on-${c.id}`" @update:model-value="(v) => toggle(c, v)" />
          <span class="car__sw" :style="{ background: colors[c.preset] ?? '#888' }" aria-hidden="true" />
          <button type="button" class="car__name" :disabled="c.selected === false" :aria-pressed="studio.carrier === c.id" :title="c.selected === false ? t('studio.carriers.offNote') : t('studio.carriers.show')" @click="studio.carrier = c.id">
            <span class="car__label">{{ c.label ?? c.id }}</span>
            <bdi dir="ltr" class="car__qty">{{ g(c.frequency_hz) }}<small>GHz</small> · {{ m(c.bandwidth_hz) }}<small>MHz</small></bdi>
          </button>
          <span v-if="c.custom" class="at-tag at-tag--custom">{{ t('studio.carriers.custom') }}</span>
          <Eye v-if="studio.carrier === c.id" :size="15" class="car__eye" role="img" :aria-label="t('studio.carriers.shown')" />
          <button type="button" class="at-icon at-icon--sm" :aria-expanded="open.has(c.id)" :aria-label="t('studio.carriers.properties', { carrier: c.label ?? c.id })" :title="t('studio.carriers.properties', { carrier: c.label ?? c.id })" :data-testid="`carrier-expand-${c.id}`" @click="toggleOpen(c.id)">
            <ChevronDown :size="16" class="car__chev" />
          </button>
        </div>
        <p v-if="status(c)" class="car__status" :class="`car__status--${status(c)!.tone}`" :data-testid="status(c)!.testid">{{ status(c)!.text }}</p>
        <div v-if="wrc27(c.id).length" class="car__warn" data-testid="carrier-wrc27"><IssueList :warnings="wrc27(c.id)" /></div>

        <div v-if="open.has(c.id)" class="car__body" :data-testid="`carrier-props-${c.id}`">
          <dl class="at-rows">
            <div><dt>{{ t('studio.carriers.id') }}</dt><dd><bdi dir="ltr">{{ c.id }}</bdi></dd></div>
            <div><dt>{{ t('studio.carriers.preset') }}</dt><dd><bdi dir="ltr">{{ techById.get(c.preset)?.label ?? c.preset }}</bdi></dd></div>
            <div v-if="derived(c.id)"><dt>{{ t('studio.carriers.generation') }}</dt><dd><bdi dir="ltr">{{ derived(c.id)!.generation.toUpperCase() }}</bdi></dd></div>
            <div><dt>{{ t('studio.carriers.gas') }}</dt><dd><bdi v-if="gas(c).qty" dir="ltr" class="num">{{ gas(c).qty }}</bdi><span v-if="gas(c).qty"> · </span>{{ gas(c).text }}</dd></div>
            <div v-if="derived(c.id)">
              <dt>{{ t('studio.carriers.transmitting') }}</dt>
              <dd>
                <span v-if="!derived(c.id)!.transmitting_stations.length" class="at-note at-note--warn">{{ t('studio.result.noTransmitter') }}</span>
                <span v-else class="car__stations"><bdi v-for="s in derived(c.id)!.transmitting_stations" :key="s" dir="ltr" class="car__chip">{{ s }}</bdi></span>
              </dd>
            </div>
            <div v-if="traces(c.id)">
              <dt>{{ t('studio.carriers.traces') }}</dt>
              <dd class="num">{{ traces(c.id)!.missing ? t('studio.carriers.tracesMissing', { missing: traces(c.id)!.missing, jobs: traces(c.id)!.jobs }) : t('studio.carriers.tracesAll', { jobs: traces(c.id)!.jobs }) }}</dd>
            </div>
          </dl>
          <p v-if="c.custom" class="at-note">{{ t('studio.carriers.customNote') }}</p>
          <IssueList :warnings="otherWarnings(c.id)" />
          <form class="car__edit" :aria-label="t('studio.carriers.edit')" @submit.prevent="run('customize', { carrier_id: c.id, frequency_hz: (edits[c.id]?.f ?? 0) * 1e9, bandwidth_hz: (edits[c.id]?.b ?? 0) * 1e6 })">
            <EngField :model-value="edits[c.id]?.f ?? null" :label="t('studio.carriers.frequency')" unit="GHz" :step="0.01" :testid="`carrier-f-${c.id}`" @commit="(v) => (edits[c.id] = { f: Number(v), b: edits[c.id]?.b ?? null })" />
            <EngField :model-value="edits[c.id]?.b ?? null" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" :testid="`carrier-b-${c.id}`" @commit="(v) => (edits[c.id] = { f: edits[c.id]?.f ?? null, b: Number(v) })" />
            <button type="submit" class="at-btn at-btn--secondary car__apply" :disabled="busy" :data-testid="`carrier-apply-${c.id}`">{{ t('studio.carriers.apply') }}</button>
          </form>
          <p class="at-note">{{ t('studio.carriers.traceTag') }} · {{ t('studio.carriers.editNote') }}</p>
          <div v-if="c.added"><button type="button" class="at-btn at-btn--danger" :disabled="busy" :data-testid="`carrier-remove-${c.id}`" @click="run('remove', { carrier_id: c.id })"><Trash2 :size="15" aria-hidden="true" />{{ t('studio.carriers.remove') }}</button></div>
        </div>
      </li>
    </ul>
    <p v-if="error" class="at-note at-note--bad cs__error" role="alert" data-testid="carrier-error">{{ error }}</p>

    <section v-if="studio.config" class="at-sec">
      <h3 class="at-sec__title">{{ t('studio.carriers.add') }} <span class="at-tag at-tag--warn">{{ t('studio.carriers.traceTag') }}</span></h3>
      <p class="at-note">{{ t('studio.carriers.addNote') }}</p>
      <v-menu location="bottom start" max-height="360">
        <template #activator="{ props: menu, isActive }">
          <button v-bind="menu" type="button" class="cs__select" :class="{ 'cs__select--open': isActive }" :aria-label="t('studio.carriers.preset')" data-testid="carrier-add-preset">
            <span class="cs__select-label">{{ t('studio.carriers.preset') }}</span>
            <span class="cs__select-row"><span class="cs__select-value">{{ presets.find((p) => p.id === adding.preset)?.label ?? adding.preset }}</span><ChevronsUpDown :size="14" aria-hidden="true" class="cs__chev" /></span>
          </button>
        </template>
        <div class="at-pop cs__pop">
          <v-list density="compact" bg-color="transparent" :aria-label="t('studio.carriers.preset')">
            <v-list-item v-for="p in presets" :key="p.id" :active="p.id === adding.preset" @click="adding.preset = p.id">
              <span class="cs__item">{{ p.label }} · <bdi dir="ltr">{{ g(p.frequency_hz) }} GHz</bdi></span>
            </v-list-item>
          </v-list>
        </div>
      </v-menu>
      <form class="car__edit" data-testid="carrier-add" @submit.prevent="run('add', { preset: adding.preset, frequency_hz: (adding.f ?? 0) * 1e9, bandwidth_hz: (adding.b ?? 0) * 1e6 })">
        <EngField :model-value="adding.f" :label="t('studio.carriers.frequency')" unit="GHz" :step="0.01" testid="carrier-add-f" @commit="(v) => (adding.f = Number(v))" />
        <EngField :model-value="adding.b" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" testid="carrier-add-b" @commit="(v) => (adding.b = Number(v))" />
        <button type="submit" class="at-btn at-btn--secondary car__apply" :disabled="busy" data-testid="carrier-add-submit"><Plus :size="15" aria-hidden="true" />{{ t('studio.carriers.addButton') }}</button>
      </form>
    </section>
    <section v-if="studio.config" class="at-sec">
      <h3 class="at-sec__title">{{ t('studio.carriers.equal') }}</h3>
      <form class="car__edit car__edit--two" @submit.prevent="run('equal_bandwidth', { bandwidth_hz: (equal ?? 0) * 1e6 })">
        <EngField :model-value="equal" :label="t('studio.carriers.bandwidth')" unit="MHz" :step="10" :hint="t('studio.carriers.equalNote')" testid="carrier-equal" @commit="(v) => (equal = Number(v))" />
        <button type="submit" class="at-btn at-btn--secondary car__apply" :disabled="busy">{{ t('studio.carriers.equalButton') }}</button>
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
.cs__state {
  margin: 12px 16px;
}
.cs__list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 2px;
  padding: 8px;
}
.cs__error {
  padding-inline: 16px;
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
  padding-inline: 6px;
}
.car__sw {
  flex: none;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
}
.car--off .car__sw {
  opacity: 0.4;
}
.car__name {
  display: grid;
  flex: 1;
  gap: 1px;
  min-inline-size: 0;
  padding: 4px 6px;
  border-radius: 6px;
  text-align: start;
}
.car__name:hover:not(:disabled) {
  background: rgba(var(--v-theme-ink), 0.05);
}
.car__name:disabled {
  cursor: not-allowed;
}
.car__label {
  overflow: hidden;
  font-size: 0.875rem;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.car--off .car__label {
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.car__qty {
  justify-self: start;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
.car__qty small {
  margin-inline-start: 2px;
  font-size: 0.6875rem;
  color: rgb(var(--v-theme-ink-3));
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
.car__status {
  margin-block: -4px 6px;
  margin-inline: 54px 14px;
  font-size: 0.75rem;
  line-height: 1.4;
}
.car__status--custom {
  color: rgb(var(--v-theme-class-custom));
}
.car__status--warn {
  color: rgb(var(--v-theme-warning));
}
.car__warn {
  padding: 0 14px 8px;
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
.car__chip {
  display: inline-flex;
  align-items: center;
  block-size: 20px;
  padding-inline: 7px;
  border-radius: 999px;
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  background: rgb(var(--v-theme-surface));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.car__edit {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  align-items: end;
  gap: 8px;
}
.car__edit--two {
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
}
.car__edit--two .car__apply {
  margin-block-start: 20px;
}
.car__apply {
  block-size: 34px;
}
.cs__select {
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
.cs__select:hover,
.cs__select--open {
  border-color: rgb(var(--v-theme-ink-2));
}
.cs__select-label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.cs__select-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.cs__select-value {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.875rem;
  font-weight: 500;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.cs__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.cs__item {
  font-size: 0.875rem;
}
@media (prefers-reduced-motion: reduce) {
  .car__chev {
    transition: none;
  }
}
/* a long list scrolls inside its popover (it never runs past the window) */
.cs__pop {
  max-block-size: min(420px, calc(100dvh - 96px));
  overflow: auto;
  overscroll-behavior: contain;
}
</style>
