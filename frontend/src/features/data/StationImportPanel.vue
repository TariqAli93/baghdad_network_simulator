<script setup lang="ts">
/**
 * Station import (CSV, GeoJSON, KML), a reusable panel the Studio mounts: the file is placed by the backend with
 * the core's own placement (bns.app.station_import, ws.place) and shown before anything changes; the answer is
 * checked with Zod; "Add" emits the accepted stations, which the Studio applies as ONE undoable edit. Refused rows
 * keep the core's reason code (translated here). Props and events unchanged (the Studio's dialog owns the frame).
 */
import { LoaderCircle, Plus, Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import { previewStations } from '@/features/data/api'
import FileField from '@/features/data/FileField.vue'
import { STATION_FORMATS, acceptedStations, formatOf, type StationFormat, type StationImport } from '@/features/data/schemas'

const props = defineProps<{ experimentId: string; config?: object | null }>()
const emit = defineEmits<{ apply: [stations: Record<string, unknown>[]] }>()
const { t, te } = useI18n()

const file = ref<File | null>(null)
const format = ref<StationFormat>('csv')
const busy = ref(false)
const failure = ref<string | null>(null)
const preview = ref<StationImport | null>(null)
watch(file, (f) => {
  preview.value = null
  failure.value = null
  const guess = f ? formatOf(f.name) : null
  if (guess) format.value = guess
})
const formats = STATION_FORMATS.map((f) => ({ value: f, label: f.toUpperCase(), ltr: true }))

async function run(): Promise<void> {
  if (!file.value) return
  busy.value = true
  failure.value = null
  try {
    preview.value = await previewStations(props.experimentId, file.value, format.value, props.config ?? null)
  } catch (e) {
    preview.value = null
    failure.value = e instanceof ApiError ? (e.offline ? t('common.offline') : e.message) : t('data.stations.invalid', { message: String((e as Error).message ?? e) })
  } finally {
    busy.value = false
  }
}

const reason = (code: string | null) => (code && te(`data.stations.codes.${code}`) ? t(`data.stations.codes.${code}`) : (code ?? ''))
function placedText(s: Record<string, unknown>): string {
  return s.mount === 'rooftop'
    ? t('data.stations.placed.rooftop', { building: String(s.building_id ?? '') })
    : t('data.stations.placed.hypothetical', { height: Number(s.antenna_height_m).toFixed(1) })
}
const stations = computed(() => (preview.value ? acceptedStations(preview.value) : []))
function apply(): void {
  if (stations.value.length) emit('apply', stations.value)
}
</script>

<template>
  <section class="si" data-testid="station-import" :aria-label="t('data.stations.title')">
    <p class="at-note">{{ t('data.stations.formats') }}</p>
    <FileField :label="t('data.stations.file')" accept=".csv,.txt,.geojson,.json,.kml" testid="station-file" @change="(f) => (file = f)" />
    <div class="si__row">
      <Segmented v-model="format" :options="formats" :label="t('data.stations.format')" size="sm" />
      <ExplainedAction :reason="file ? null : t('data.common.chooseFirst')">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!file || busy" :aria-busy="busy" data-testid="station-preview" @click="run">
          <LoaderCircle v-if="busy" :size="15" class="at-spin" aria-hidden="true" />
          <Upload v-else :size="15" aria-hidden="true" />{{ t('data.stations.preview') }}
        </button>
      </ExplainedAction>
    </div>
    <p v-if="failure" class="at-note at-note--bad" role="alert">{{ failure }}</p>
    <template v-if="preview">
      <p class="si__sum" role="status" data-testid="station-summary">{{ t('data.stations.summary', { accepted: preview.accepted, refused: preview.refused }) }}</p>
      <div class="si__rows">
        <table class="at-table at-table--compact" data-testid="station-rows">
          <tbody>
            <tr v-for="r in preview.rows" :key="r.index" :class="{ 'si__off': !r.station }">
              <td class="num">{{ r.index }}</td>
              <td><bdi dir="auto">{{ r.name }}</bdi></td>
              <td v-if="r.station"><bdi dir="ltr">{{ r.station.station_id }}</bdi> · {{ placedText(r.station) }}</td>
              <td v-else class="si__why" :data-code="r.code">{{ reason(r.code) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="si__row">
        <ExplainedAction :reason="stations.length ? null : t('data.stations.noneAccepted')">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!stations.length" data-testid="station-apply" @click="apply">
            <Plus :size="15" aria-hidden="true" />{{ t('data.stations.apply', { n: stations.length }) }}
          </button>
        </ExplainedAction>
        <span class="at-note">{{ t('data.stations.applyNote') }}</span>
      </div>
    </template>
  </section>
</template>

<style scoped>
.si {
  display: grid;
  gap: 12px;
}
.si__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}
.si__sum {
  font-size: 0.875rem;
  font-weight: 600;
}
.si__rows {
  max-block-size: 16rem;
  overflow: auto;
  border-radius: 8px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.si__off td {
  color: rgb(var(--v-theme-ink-3));
}
.si__off td.si__why {
  color: rgb(var(--v-theme-warning));
}
</style>
