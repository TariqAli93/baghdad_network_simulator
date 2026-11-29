<script setup lang="ts">
/**
 * The area's data: its OpenStreetMap snapshot (import a local file, or download from the Overpass API after an
 * explicit confirmation; a snapshot is never overwritten), scene builds (scripts/build_dataset.py in the
 * background, one at a time, followed on the event stream with its log tail) and the built variants.
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Box, CloudDownload, FileUp } from '@lucide/vue'
import { computed, ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import { errorInfo } from '@/features/projects/util'
import { areaApi, isActive, keys, type Build, type OsmFormat } from '@/features/study-area/api'
import BuildCard from '@/features/study-area/BuildCard.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import IssueList from '@/features/study-area/IssueList.vue'
import { useStudyAreaStore } from '@/features/study-area/store'
import { stamp } from '@/lib/format'

const { t } = useI18n()
const d = useStudyAreaData()
const store = useStudyAreaStore()
const qc = useQueryClient()
const name = d.areaName

const snapshot = useQuery({
  queryKey: computed(() => keys.snapshot(name.value)),
  queryFn: ({ signal }) => areaApi.snapshot(name.value, signal).catch((e) => (e instanceof ApiError && e.status === 404 ? null : Promise.reject(e))),
  enabled: computed(() => !!name.value),
})
const options = useQuery({ queryKey: computed(() => keys.buildOptions(name.value)), queryFn: ({ signal }) => areaApi.buildOptions(name.value, signal), enabled: computed(() => !!name.value) })
const builds = useQuery({
  queryKey: computed(() => keys.builds(name.value)),
  queryFn: ({ signal }) => areaApi.builds(name.value, signal),
  enabled: computed(() => !!name.value),
  // the event stream invalidates on every state change; while a build runs the list also polls (log tail)
  refetchInterval: (q) => ((q.state.data as Build[] | undefined)?.some((b) => isActive(b.state)) ? 1500 : false),
})
const latest = computed(() => builds.data.value?.[0] ?? null)
const followed = useQuery({
  queryKey: computed(() => keys.build(latest.value?.id ?? '')),
  queryFn: ({ signal }) => areaApi.build(latest.value!.id, signal),
  enabled: computed(() => !!latest.value),
  refetchInterval: (q) => (isActive((q.state.data as Build | undefined)?.state) ? 1500 : false),
})

// ------------------------------------------------------------------ snapshot
const format = ref<OsmFormat>('overpass_json')
const file = shallowRef<File | null>(null)
const busy = ref<'upload' | 'fetch' | 'build' | null>(null)
const failure = shallowRef<unknown>(null)
const confirmFetch = ref(false)
const lastWarnings = shallowRef<{ code: string; message: string; details: Record<string, unknown> }[]>([])

function picked(e: Event): void {
  const f = (e.target as HTMLInputElement).files?.[0] ?? null
  file.value = f
  if (f && /\.osm$/i.test(f.name)) format.value = 'osm_xml'
  if (f && /\.json$/i.test(f.name)) format.value = 'overpass_json'
}

async function refresh(): Promise<void> {
  await qc.invalidateQueries({ queryKey: keys.areas() })
}

async function act(kind: 'upload' | 'fetch', run: () => Promise<{ warnings?: typeof lastWarnings.value }>): Promise<void> {
  busy.value = kind
  failure.value = null
  try {
    const out = await run()
    lastWarnings.value = out.warnings ?? []
    await refresh()
  } catch (e) {
    failure.value = e
  } finally {
    busy.value = null
  }
}
const upload = () => file.value && act('upload', () => areaApi.upload(name.value, file.value!, format.value))
async function fetchOnline(): Promise<void> {
  confirmFetch.value = false
  await act('fetch', () => areaApi.fetch(name.value))
}

// ------------------------------------------------------------------ build
const heightModel = ref<string | null>(null)
const seed = ref<number | null>(null)
const footprints = ref<string[]>([])
const modelOptions = computed(() => [{ value: null, title: t('studyArea.dataset.noModel') }, ...(options.data.value?.height_models ?? []).map((m) => ({ value: m.name, title: m.name }))])
const footprintOptions = computed(() => (options.data.value?.footprint_datasets ?? []).filter((f) => f.available))
const running = computed(() => (builds.data.value ?? []).find((b) => isActive(b.state)) ?? null)

async function build(): Promise<void> {
  busy.value = 'build'
  failure.value = null
  try {
    await areaApi.startBuild(name.value, { height_model: heightModel.value, seed: heightModel.value ? seed.value : null, add_footprints: footprints.value })
    await qc.invalidateQueries({ queryKey: keys.builds(name.value) })
  } catch (e) {
    failure.value = e
  } finally {
    busy.value = null
  }
}

function failureText(e: unknown): string {
  const i = errorInfo(e)
  if (i.offline) return t('common.offline')
  return `${i.code ?? ''}: ${i.message}`
}
const source = computed(() => {
  const s = snapshot.data.value?.source ?? {}
  return String(s.kind ?? '') === 'overpass' || snapshot.data.value?.fetched_utc ? t('studyArea.dataset.fromOverpass') : t('studyArea.dataset.fromFile', { name: String(s.filename ?? '—') })
})
const variants = computed(() => d.area.value?.variants ?? [])
function openVariant(v: string): void {
  if (d.area.value) store.variantByArea[d.area.value.name] = v
}
</script>

<template>
  <div class="tw:grid tw:gap-0 tw:text-xs">
    <section class="tw:grid tw:gap-1.5 tw:border-b tw:border-line tw:px-3 tw:py-2.5" :aria-label="t('studyArea.dataset.snapshot')">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.dataset.snapshot') }}</h3>
      <template v-if="snapshot.data.value">
        <p data-testid="snapshot-present">{{ source }} · <bdi dir="ltr" class="mono tw:text-2xs!">{{ snapshot.data.value.name }} · SHA-256 {{ (snapshot.data.value.sha256 ?? '').slice(0, 12) }}</bdi></p>
        <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.dataset.recorded', { when: stamp(snapshot.data.value.fetched_utc ?? snapshot.data.value.imported_utc) }) }} · {{ snapshot.data.value.licence }}</p>
        <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.dataset.immutable') }}</p>
      </template>
      <template v-else-if="snapshot.isSuccess.value">
        <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.dataset.noSnapshot') }}</p>
        <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
          <label class="tw:inline-flex tw:items-center tw:gap-1">
            <span class="tw:sr-only">{{ t('studyArea.dataset.file') }}</span>
            <input type="file" accept=".json,.osm,application/json,application/xml" data-testid="snapshot-file" class="tw:max-w-48 tw:text-2xs" @change="picked" />
          </label>
          <select v-model="format" class="fmt tw:text-2xs" :aria-label="t('studyArea.dataset.format')" data-testid="snapshot-format">
            <option value="overpass_json">{{ t('studyArea.dataset.formats.overpass_json') }}</option>
            <option value="osm_xml">{{ t('studyArea.dataset.formats.osm_xml') }}</option>
          </select>
          <v-btn size="small" variant="outlined" :disabled="!file || !!busy" :loading="busy === 'upload'" data-testid="snapshot-upload" @click="upload">
            <FileUp :size="14" class="tw:me-1" />{{ t('studyArea.dataset.import') }}
          </v-btn>
        </div>
        <v-btn size="small" variant="text" class="tw:self-start" :disabled="!!busy" :loading="busy === 'fetch'" data-testid="snapshot-fetch" @click="confirmFetch = true">
          <CloudDownload :size="14" class="tw:me-1" />{{ t('studyArea.dataset.fetch') }}
        </v-btn>
      </template>
      <IssueList :issues="lastWarnings" kind="warning" />
    </section>

    <section class="tw:grid tw:gap-1.5 tw:border-b tw:border-line tw:px-3 tw:py-2.5" :aria-label="t('studyArea.dataset.build')">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.dataset.build') }}</h3>
      <div class="tw:grid tw:grid-cols-2 tw:gap-2">
        <v-select v-model="heightModel" :items="modelOptions" :label="t('studyArea.dataset.heightModel')" density="compact" hide-details data-testid="build-model" />
        <v-text-field v-model.number="seed" type="number" :disabled="!heightModel" :label="t('studyArea.dataset.seed')" :placeholder="String(options.data.value?.default_seed ?? 42)" density="compact" hide-details />
      </div>
      <p v-if="heightModel" class="tw:text-2xs tw:text-warn">{{ t('studyArea.dataset.modelNote') }}</p>
      <div v-if="footprintOptions.length" class="tw:flex tw:flex-wrap tw:gap-2">
        <v-checkbox v-for="f in footprintOptions" :key="f.key" v-model="footprints" :value="f.key" :label="t('studyArea.dataset.addFootprints', { name: f.name })" density="compact" hide-details />
      </div>
      <div class="tw:flex tw:items-center tw:gap-2">
        <v-btn color="primary" size="small" :disabled="!snapshot.data.value || !!running || !!busy" :loading="busy === 'build'" data-testid="build-start" @click="build">
          <Box :size="14" class="tw:me-1" />{{ t('studyArea.dataset.startBuild') }}
        </v-btn>
        <span v-if="!snapshot.data.value" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.dataset.needSnapshot') }}</span>
      </div>
      <p v-if="failure" role="alert" class="tw:text-2xs tw:text-bad" data-testid="dataset-error"><bdi dir="ltr" class="mono">{{ failureText(failure) }}</bdi></p>
      <BuildCard v-if="followed.data.value ?? latest" :build="(followed.data.value ?? latest)!" />
    </section>

    <section class="tw:grid tw:gap-1 tw:px-3 tw:py-2.5" :aria-label="t('studyArea.dataset.variants')">
      <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.dataset.variants') }}</h3>
      <p v-if="!variants.length" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.dataset.noVariants') }}</p>
      <ul v-else class="tw:list-none tw:grid tw:gap-0.5 tw:ps-0" data-testid="variants">
        <li v-for="v in variants" :key="v">
          <button type="button" class="tw:text-start tw:underline-offset-2 hover:tw:underline" :aria-pressed="d.variant.value === v" @click="openVariant(v)">
            <bdi dir="ltr" class="mono tw:text-2xs!" :class="d.variant.value === v ? 'tw:text-accent' : 'tw:text-ink'">{{ v }}</bdi>
          </button>
        </li>
      </ul>
    </section>

    <v-dialog v-model="confirmFetch" max-width="440">
      <v-card :title="t('studyArea.dataset.fetchTitle')">
        <v-card-text class="tw:text-xs">{{ t('studyArea.dataset.fetchText') }}</v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="confirmFetch = false">{{ t('common.cancel') }}</v-btn>
          <v-btn color="primary" variant="flat" data-testid="fetch-confirm" @click="fetchOnline">{{ t('studyArea.dataset.fetchConfirm') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<style scoped>
.fmt {
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 4px;
  padding: 2px 4px;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-ink));
}
</style>
