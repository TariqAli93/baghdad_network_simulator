<script setup lang="ts">
/**
 * The experiment's carriers (parity with the legacy workspace): on/off, another frequency or bandwidth for a carrier,
 * an added carrier derived from a preset, removing an added carrier, equal bandwidth for all, reset to the presets.
 * Every change of frequency or bandwidth goes through the backend (bns.app.carriers: customize, add, remove,
 * equal_bandwidth), which refuses what the models do not cover; stations follow renamed or removed carriers.
 * Selecting a carrier is a plain flag of the configuration.
 */
import { Plus, RotateCcw, Trash2 } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { editCarriers } from '@/api/generated/experiments/experiments'
import type { CarrierEditInOp } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import Qty from '@/components/Qty.vue'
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
const editing = ref<string | null>(null)
const values = ref({ f: '', b: '' })
const adding = ref({ preset: 'nr_3500', f: '3.55', b: '100' })
const equal = ref('100')

const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
const techById = computed(() => new Map((d.technologies.data.value ?? []).map((x) => [x.id, x])))
const presets = computed(() => d.technologies.data.value ?? [])
const ghz = (hz: number) => String(Number((hz / 1e9).toFixed(4)))
const mhz = (hz: number) => String(Number((hz / 1e6).toFixed(3)))
const transmitters = (id: string) => design.validation.value?.carriers.find((c) => c.carrier_id === id)?.transmitting_stations.length ?? null

function status(c: CarrierRecord): string | undefined {
  return techById.value.get(c.preset)?.status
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
    editing.value = null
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

function startEdit(c: CarrierRecord): void {
  editing.value = c.id
  values.value = { f: ghz(c.frequency_hz), b: mhz(c.bandwidth_hz) }
}
</script>

<template>
  <div class="tw:grid tw:content-start tw:gap-2 tw:p-2" data-testid="carriers-panel">
    <p class="tw:px-1 tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.traceTag') }}</p>
    <ul class="tw:grid tw:gap-1">
      <li v-for="c in d.carriers.value" :key="c.id" class="tw:rounded-control tw:border tw:border-line tw:px-2 tw:py-1.5" :class="{ 'tw:opacity-60': c.selected === false }" :data-carrier="c.id">
        <div class="tw:flex tw:items-center tw:gap-2">
          <v-checkbox-btn :model-value="c.selected !== false" density="compact" :aria-label="`${t('studio.carriers.on')} ${c.label ?? c.id}`" @update:model-value="(v: boolean | null) => toggle(c, !!v)" />
          <span class="tw:size-2.5 tw:shrink-0 tw:rounded-sm" :style="{ background: colors[c.preset] ?? '#888' }" />
          <span class="tw:min-w-0 tw:flex-1 tw:truncate tw:text-xs tw:font-medium" :title="c.id">{{ c.label ?? c.id }}</span>
          <v-chip v-if="c.custom" size="x-small" color="warning">{{ t('studio.carriers.custom') }}</v-chip>
          <v-btn v-if="c.added" icon size="x-small" variant="text" color="error" :aria-label="t('studio.carriers.remove')" :title="t('studio.carriers.remove')" :disabled="busy" @click="run('remove', { carrier_id: c.id })"><Trash2 :size="13" /></v-btn>
        </div>
        <button v-if="editing !== c.id" type="button" class="tw:mt-0.5 tw:flex tw:gap-3 tw:text-2xs tw:text-ink-2 hover:tw:text-ink" :title="t('studio.carriers.edit')" @click="startEdit(c)">
          <Qty :value="ghz(c.frequency_hz)" unit="GHz" />
          <Qty :value="mhz(c.bandwidth_hz)" unit="MHz" />
          <span class="tw:text-ink-3">{{ c.custom ? (c.gas === 'p676' ? t('studio.carriers.p676', { g: Number(c.gas_db_per_km ?? 0).toPrecision(3) }) : c.gas === 'omitted' ? t('studio.carriers.noGas') : t('studio.carriers.custom')) : t('studio.carriers.presetState') }}</span>
        </button>
        <form v-else class="tw:mt-1 tw:grid tw:grid-cols-[1fr_1fr_auto] tw:items-end tw:gap-1.5" @submit.prevent="run('customize', { carrier_id: c.id, frequency_hz: Number(values.f) * 1e9, bandwidth_hz: Number(values.b) * 1e6 })">
          <v-text-field v-model="values.f" :label="t('studio.carriers.frequency')" suffix="GHz" inputmode="decimal" dir="ltr" />
          <v-text-field v-model="values.b" :label="t('studio.carriers.bandwidth')" suffix="MHz" inputmode="decimal" dir="ltr" />
          <v-btn type="submit" size="small" variant="outlined" :loading="busy">{{ t('studio.carriers.apply') }}</v-btn>
        </form>
        <p v-if="(design.validation.value?.candidate_6g ?? []).includes(c.id)" class="tw:mt-0.5 tw:text-2xs tw:text-class-custom" data-testid="carrier-candidate-6g">{{ t('studio.carriers.candidate6g') }}</p>
        <p v-else-if="status(c) === 'assumed'" class="tw:mt-0.5 tw:text-2xs tw:text-warn">{{ t('studio.carriers.assumed') }}</p>
        <p v-if="c.custom" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.customNote') }}</p>
        <IssueList class="tw:mt-0.5" :warnings="design.warnings.value.filter((w) => w.carrier === c.id && w.code === 'carrier_outside_wrc27')" data-testid="carrier-wrc27" />
        <p v-if="c.selected !== false && transmitters(c.id) !== null" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.stations', { n: transmitters(c.id) }) }}</p>
      </li>
    </ul>
    <p v-if="error" class="tw:px-1 tw:text-2xs tw:text-bad" role="alert" data-testid="carrier-error">{{ error }}</p>

    <details class="tw:rounded-control tw:border tw:border-line tw:px-2 tw:py-1.5">
      <summary class="tw:cursor-pointer tw:text-xs tw:font-medium">{{ t('studio.carriers.add') }}</summary>
      <p class="tw:mt-1 tw:text-2xs tw:text-ink-3">{{ t('studio.carriers.addNote') }}</p>
      <form class="tw:mt-1.5 tw:grid tw:gap-1.5" @submit.prevent="run('add', { preset: adding.preset, frequency_hz: Number(adding.f) * 1e9, bandwidth_hz: Number(adding.b) * 1e6 })">
        <v-select v-model="adding.preset" :items="presets.map((p) => ({ value: p.id, title: `${p.label} · ${ghz(p.frequency_hz)} GHz` }))" :label="t('studio.carriers.preset')" />
        <div class="tw:grid tw:grid-cols-2 tw:gap-1.5">
          <v-text-field v-model="adding.f" :label="t('studio.carriers.frequency')" suffix="GHz" inputmode="decimal" dir="ltr" />
          <v-text-field v-model="adding.b" :label="t('studio.carriers.bandwidth')" suffix="MHz" inputmode="decimal" dir="ltr" />
        </div>
        <v-btn type="submit" size="small" variant="outlined" :prepend-icon="Plus" :loading="busy">{{ t('studio.carriers.addButton') }}</v-btn>
      </form>
    </details>

    <form class="tw:grid tw:grid-cols-[1fr_auto] tw:items-end tw:gap-1.5 tw:rounded-control tw:border tw:border-line tw:px-2 tw:py-1.5" @submit.prevent="run('equal_bandwidth', { bandwidth_hz: Number(equal) * 1e6 })">
      <v-text-field v-model="equal" :label="t('studio.carriers.equal')" suffix="MHz" inputmode="decimal" dir="ltr" :hint="t('studio.carriers.equalNote')" persistent-hint />
      <v-btn type="submit" size="small" variant="outlined" :loading="busy">{{ t('studio.carriers.equalButton') }}</v-btn>
    </form>
    <v-btn size="small" variant="text" :prepend-icon="RotateCcw" :disabled="busy" @click="run('reset', {})">{{ t('studio.carriers.reset') }}</v-btn>
  </div>
</template>
