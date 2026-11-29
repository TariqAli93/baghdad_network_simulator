<script setup lang="ts">
/**
 * Parameters and their sources (P17; the legacy Radio page): every radio-system parameter, rate mapping and
 * scenario with value, unit, status and the registry entries it cites (GET /parameters), and the scenarios with
 * their noise power and peak EIRP (GET /radio). A row opens its source panel (SourcePanel, the same panel the Studio
 * opens for any radio parameter). Configured texts are shown as recorded (English). Shannon is reported for every
 * band; the practical rate mapping is listed beside it, never instead.
 */
import { X } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetRadioOverview, useListParameterSources } from '@/api/generated/catalog/catalog'
import Qty from '@/components/Qty.vue'
import StateBlock from '@/components/StateBlock.vue'
import SourceList from '@/features/reports/SourceList.vue'
import SourcePanel from '@/features/reports/SourcePanel.vue'
import { sourceGroups, valueText } from '@/features/reports/exports'
import { useIsolatedText } from '@/features/roadmap/useText'
import { errorMessage, ghz, mhz } from '@/lib/format'

const { t } = useI18n()
const ti = useIsolatedText()
const params = useListParameterSources({ query: { staleTime: 5 * 60_000 } })
const radio = useGetRadioOverview({ query: { staleTime: 5 * 60_000 } })
const groups = computed(() => sourceGroups(params.data.value?.rows))
const open = ref<{ entity: string; field: string } | null>(null)
const db = computed(() => params.data.value?.database as Record<string, unknown> | undefined)
const paramsError = computed(() => (params.error.value ? errorMessage(params.error.value, t('common.offline')) : null))
const radioError = computed(() => (radio.error.value ? errorMessage(radio.error.value, t('common.offline')) : null))
const STATUS = ['deployed', 'assumed', 'candidate']
const statusText = (s: string) => (STATUS.includes(s) ? t(`roadmap.status.${s}`) : s)
function show(entity: string, field: string): void {
  open.value = { entity, field }
}
</script>

<template>
  <div class="ps" data-testid="parameters-section">
    <p class="ps__intro">{{ ti('reports.params.origin') }} {{ t('reports.params.openSources') }}</p>

    <StateBlock v-if="params.isLoading.value" kind="loading" :title="t('common.loading')" compact plain />
    <StateBlock v-else-if="paramsError" kind="error" :title="t('reports.params.failed')" :text="paramsError" compact>
      <v-btn size="small" variant="outlined" @click="params.refetch()">{{ t('common.retry') }}</v-btn>
    </StateBlock>
    <StateBlock v-else-if="!groups.length" kind="empty" :title="t('reports.params.empty')" compact />
    <template v-else>
      <section v-for="g in groups" :key="g.entity" class="ps__sec" :aria-labelledby="`par-${g.entity}`">
        <h3 :id="`par-${g.entity}`" class="ps__title">{{ t(`reports.params.entity.${g.entity}`) }}</h3>
        <div class="ps__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('reports.params.parameter') }}</th>
                <th scope="col" class="num">{{ t('reports.params.value') }}</th>
                <th scope="col">{{ t('reports.params.unit') }}</th>
                <th scope="col">{{ t('reports.params.status') }}</th>
                <th scope="col">{{ t('reports.params.configuration') }}</th>
                <th scope="col">{{ t('reports.params.sources') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="r in g.rows"
                :key="r.field"
                :data-testid="`param-${r.field}`"
                tabindex="0"
                @click="show(r.entity, r.field)"
                @keydown.enter.prevent="show(r.entity, r.field)"
                @keydown.space.prevent="show(r.entity, r.field)"
              >
                <td><bdi dir="ltr" class="ps__id">{{ r.field }}</bdi></td>
                <td class="num"><bdi dir="ltr">{{ valueText(r.value) }}</bdi></td>
                <td><bdi dir="ltr" class="ps__unit">{{ r.unit }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ r.status }}</bdi></td>
                <td><bdi dir="ltr" lang="en" class="ps__quiet">{{ r.configuration ?? '—' }}</bdi></td>
                <td><SourceList :sources="r.sources" compact /></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p v-if="db?.available" class="at-note">{{ t('reports.params.database', { refs: db.references, links: db.parameter_sources }) }}</p>
    </template>

    <!-- scenarios: noise power and peak EIRP (legacy Radio page) -->
    <section class="ps__sec" aria-labelledby="par-radio">
      <h3 id="par-radio" class="ps__title">{{ t('reports.params.scenarios') }}</h3>
      <StateBlock v-if="radio.isLoading.value" kind="loading" :title="t('common.loading')" compact plain />
      <StateBlock v-else-if="radioError" kind="error" :title="t('reports.params.radioFailed')" :text="radioError" compact>
        <v-btn size="small" variant="outlined" @click="radio.refetch()">{{ t('common.retry') }}</v-btn>
      </StateBlock>
      <template v-else-if="radio.data.value">
        <div class="ps__scroll">
          <table class="at-table" data-testid="radio-scenarios">
            <thead>
              <tr>
                <th scope="col">{{ t('reports.params.scenario') }}</th>
                <th scope="col" class="num">{{ t('reports.params.frequency') }}</th>
                <th scope="col" class="num">{{ t('reports.params.bandwidth') }}</th>
                <th scope="col">{{ t('reports.params.status') }}</th>
                <th scope="col" class="num">{{ t('reports.params.noise') }}</th>
                <th scope="col" class="num">{{ t('reports.params.eirp') }}</th>
                <th scope="col">{{ t('reports.params.sources') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="s in radio.data.value.scenarios"
                :key="s.id"
                tabindex="0"
                @click="show('scenario', s.id)"
                @keydown.enter.prevent="show('scenario', s.id)"
                @keydown.space.prevent="show('scenario', s.id)"
              >
                <td><bdi dir="ltr" lang="en">{{ s.label }}</bdi></td>
                <td class="num"><Qty :value="ghz(s.frequency_hz)" unit="GHz" /></td>
                <td class="num"><Qty :value="mhz(s.bandwidth_hz)" unit="MHz" /></td>
                <td>{{ statusText(s.status) }}</td>
                <td class="num"><Qty :value="s.noise_power_dbm" :digits="1" unit="dBm" /></td>
                <td class="num"><Qty :value="s.peak_eirp_dbm" :digits="1" unit="dBm" /></td>
                <td><SourceList :sources="s.sources" compact /></td>
              </tr>
            </tbody>
          </table>
        </div>
        <h4 class="ps__sub">{{ t('reports.params.rates') }}</h4>
        <div class="ps__scroll">
          <table class="at-table">
            <thead>
              <tr>
                <th scope="col">{{ t('reports.params.scenario') }}</th>
                <th scope="col">{{ t('reports.params.mapping') }}</th>
                <th scope="col">{{ t('reports.params.mappingLabel') }}</th>
                <th scope="col">{{ t('reports.params.sources') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(m, i) in radio.data.value.rate_mappings" :key="i">
                <td><bdi dir="ltr" lang="en">{{ m.scenario }}</bdi></td>
                <td><bdi dir="ltr" lang="en">{{ m['practical mapping (beside Shannon)'] }}</bdi></td>
                <td><bdi dir="ltr" lang="en" class="ps__quiet">{{ m.label }}</bdi></td>
                <td><bdi dir="ltr" class="ps__id">{{ m.sources }}</bdi></td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="at-note">{{ ti('reports.params.ratesNote') }}</p>
      </template>
    </section>

    <v-dialog :model-value="!!open" max-width="640" @update:model-value="(v) => !v && (open = null)">
      <div v-if="open" class="at-dialog" role="document">
        <div class="at-dialog__head">
          <h2 class="at-dialog__title">{{ t('reports.params.panel') }}</h2>
          <button type="button" class="at-icon at-icon--sm" :aria-label="t('reports.params.close')" @click="open = null"><X :size="16" aria-hidden="true" /></button>
        </div>
        <SourcePanel :entity="open.entity" :field="open.field" />
        <div class="at-dialog__actions">
          <v-btn variant="outlined" @click="open = null">{{ t('reports.params.close') }}</v-btn>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.ps {
  display: grid;
  gap: 28px;
}
.ps__intro {
  max-inline-size: 75ch;
  font-size: 0.8125rem;
  line-height: 1.55;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.ps__sec {
  display: grid;
  gap: 10px;
}
.ps__title {
  padding-block-end: 8px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-size: 0.9375rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ps__sub {
  margin-block-start: 8px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.ps__scroll {
  overflow-x: auto;
}
.ps__id {
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
.ps__unit,
.ps__quiet {
  color: rgb(var(--v-theme-ink-2));
}
</style>
