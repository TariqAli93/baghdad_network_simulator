<script setup lang="ts">
/**
 * Parameters and their sources (P17; the legacy Radio page): every radio-system parameter, rate mapping and
 * scenario with value, unit, status and the registry entries it cites (GET /parameters), and the scenarios with
 * their noise power and peak EIRP (GET /radio). Selecting a row opens its source panel (SourcePanel), the same
 * panel the Studio can open for any radio parameter. Configured texts are shown as recorded (English).
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRadioOverview, useListParameterSources } from '@/api/generated/catalog/catalog'
import Qty from '@/components/Qty.vue'
import { ghz, mhz } from '@/features/analysis/runs'
import QueryState from '@/features/projects/QueryState.vue'
import SourceList from '@/features/reports/SourceList.vue'
import SourcePanel from '@/features/reports/SourcePanel.vue'
import { sourceGroups, valueText } from '@/features/reports/exports'
import '@/features/analysis/sheet.css'

const { t } = useI18n()
const params = useListParameterSources({ query: { staleTime: 5 * 60_000 } })
const radio = useGetRadioOverview({ query: { staleTime: 5 * 60_000 } })
const groups = computed(() => sourceGroups(params.data.value?.rows))
const open = ref<{ entity: string; field: string } | null>(null)
const db = computed(() => params.data.value?.database as Record<string, unknown> | undefined)
</script>

<template>
  <div class="tw:h-full tw:overflow-auto tw:bg-surface tw:pb-6 tw:text-xs" data-testid="parameters-section">
    <QueryState :loading="params.isLoading.value" :error="params.error.value" :empty="!groups.length" compact @retry="params.refetch()">
      <section v-for="g in groups" :key="g.entity" :aria-labelledby="`par-${g.entity}`">
        <h2 :id="`par-${g.entity}`" class="an-sect">{{ t(`reports.params.entity.${g.entity}`) }}</h2>
        <div class="tw:overflow-x-auto tw:px-3">
          <table class="an-table">
            <thead>
              <tr>
                <th>{{ t('reports.params.parameter') }}</th>
                <th class="an-num">{{ t('reports.params.value') }}</th>
                <th>{{ t('reports.params.unit') }}</th>
                <th>{{ t('reports.params.status') }}</th>
                <th>{{ t('reports.params.configuration') }}</th>
                <th>{{ t('reports.params.sources') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in g.rows" :key="r.field" class="row" :data-testid="`param-${r.field}`" tabindex="0" @click="open = { entity: r.entity, field: r.field }" @keydown.enter="open = { entity: r.entity, field: r.field }">
                <td><bdi dir="ltr" class="mono">{{ r.field }}</bdi></td>
                <td class="an-num"><bdi dir="ltr" class="num">{{ valueText(r.value) }}</bdi></td>
                <td><bdi dir="ltr">{{ r.unit }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ r.status }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ r.configuration ?? '—' }}</bdi></td>
                <td><SourceList :sources="r.sources" compact /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">
        {{ t('reports.params.origin') }}
        <template v-if="db?.available">· {{ t('reports.params.database', { refs: db.references, links: db.parameter_sources }) }}</template>
      </p>
    </QueryState>

    <!-- scenarios: noise power and peak EIRP (legacy Radio page) -->
    <section aria-labelledby="par-radio">
      <h2 id="par-radio" class="an-sect">{{ t('reports.params.scenarios') }}</h2>
      <QueryState :loading="radio.isLoading.value" :error="radio.error.value" :empty="!radio.data.value" compact @retry="radio.refetch()">
        <div class="tw:overflow-x-auto tw:px-3">
          <table class="an-table" data-testid="radio-scenarios">
            <thead>
              <tr>
                <th>{{ t('reports.params.scenario') }}</th>
                <th class="an-num">{{ t('reports.params.frequency') }}</th>
                <th class="an-num">{{ t('reports.params.bandwidth') }}</th>
                <th>{{ t('reports.params.status') }}</th>
                <th class="an-num">{{ t('reports.params.noise') }}</th>
                <th class="an-num">{{ t('reports.params.eirp') }}</th>
                <th>{{ t('reports.params.sources') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in radio.data.value?.scenarios ?? []" :key="s.id" class="row" tabindex="0" @click="open = { entity: 'scenario', field: s.id }" @keydown.enter="open = { entity: 'scenario', field: s.id }">
                <td><bdi dir="ltr" lang="en">{{ s.label }}</bdi></td>
                <td class="an-num"><Qty :value="ghz(s.frequency_hz)" unit="GHz" /></td>
                <td class="an-num"><Qty :value="mhz(s.bandwidth_hz)" unit="MHz" /></td>
                <td>{{ t(`analysis.status.${s.status}`) }}</td>
                <td class="an-num"><Qty :value="s.noise_power_dbm" :digits="1" unit="dBm" /></td>
                <td class="an-num"><Qty :value="s.peak_eirp_dbm" :digits="1" unit="dBm" /></td>
                <td><SourceList :sources="s.sources" compact /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <h3 class="tw:px-4 tw:pt-3 tw:text-2xs tw:font-semibold tw:text-ink-3">{{ t('reports.params.rates') }}</h3>
        <div class="tw:overflow-x-auto tw:px-3">
          <table class="an-table">
            <tbody>
              <tr v-for="(m, i) in radio.data.value?.rate_mappings ?? []" :key="i">
                <td><bdi dir="ltr" lang="en">{{ m.scenario }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ m['practical mapping (beside Shannon)'] }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ m.label }}</bdi></td>
                <td><bdi dir="ltr" class="mono">{{ m.sources }}</bdi></td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="tw:px-4 tw:pt-2 tw:text-2xs tw:text-ink-3">{{ t('reports.params.ratesNote') }}</p>
      </QueryState>
    </section>

    <v-dialog :model-value="!!open" max-width="640" @update:model-value="(v) => !v && (open = null)">
      <v-card v-if="open" :title="t('reports.params.panel')">
        <v-card-text><SourcePanel :entity="open.entity" :field="open.field" /></v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="open = null">{{ t('reports.params.close') }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<style scoped>
.row {
  cursor: pointer;
}
.row:hover,
.row:focus-visible {
  background: rgb(var(--v-theme-surface-variant));
}
</style>
