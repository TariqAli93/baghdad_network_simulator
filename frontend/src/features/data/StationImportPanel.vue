<script setup lang="ts">
/**
 * Station import (CSV, GeoJSON, KML), a reusable panel the Studio mounts: the file is placed by the backend with
 * the core's own placement (bns.app.station_import, ws.place) and shown before anything changes; the answer is
 * checked with Zod; "Add" emits the accepted stations, which the Studio applies as ONE undoable edit. Refused rows
 * keep the core's reason code (translated here).
 */
import { Upload } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import { previewStations } from '@/features/data/api'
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

function onFile(e: Event): void {
  file.value = (e.target as HTMLInputElement).files?.[0] ?? null
}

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
  <section class="tw:grid tw:gap-2 tw:text-xs" data-testid="station-import" :aria-label="t('data.stations.title')">
    <h3 class="tw:font-semibold tw:text-ink">{{ t('data.stations.title') }}</h3>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('data.stations.formats') }}</p>
    <label class="tw:grid tw:gap-1">
      <span class="tw:text-2xs tw:text-ink-3">{{ t('data.stations.file') }}</span>
      <input type="file" accept=".csv,.txt,.geojson,.json,.kml" data-testid="station-file" @change="onFile" />
    </label>
    <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
      <v-btn-toggle v-model="format" mandatory density="compact" :aria-label="t('data.stations.format')">
        <v-btn v-for="f in STATION_FORMATS" :key="f" :value="f" height="26" class="tw:text-2xs">{{ f.toUpperCase() }}</v-btn>
      </v-btn-toggle>
      <v-btn size="small" variant="outlined" :prepend-icon="Upload" :disabled="!file || busy" :loading="busy" data-testid="station-preview" @click="run">{{ t('data.stations.preview') }}</v-btn>
    </div>
    <p v-if="failure" class="tw:text-bad" role="alert">{{ failure }}</p>
    <template v-if="preview">
      <p class="tw:font-medium" data-testid="station-summary">{{ t('data.stations.summary', { accepted: preview.accepted, refused: preview.refused }) }}</p>
      <div class="tw:max-h-64 tw:overflow-auto">
        <table class="an-table" data-testid="station-rows">
          <tbody>
            <tr v-for="r in preview.rows" :key="r.index" :class="r.station ? '' : 'tw:text-ink-3'">
              <td class="num">{{ r.index }}</td>
              <td><bdi dir="auto">{{ r.name }}</bdi></td>
              <td v-if="r.station">
                <bdi dir="ltr" class="mono">{{ r.station.station_id }}</bdi> · {{ placedText(r.station) }}
              </td>
              <td v-else class="tw:text-warn" :data-code="r.code">{{ reason(r.code) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <v-btn color="primary" size="small" :disabled="!stations.length" data-testid="station-apply" @click="apply">{{ t('data.stations.apply', { n: stations.length }) }}</v-btn>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('data.stations.applyNote') }}</p>
    </template>
  </section>
</template>
