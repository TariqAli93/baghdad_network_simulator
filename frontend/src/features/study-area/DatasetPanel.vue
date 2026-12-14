<script setup lang="ts">
/**
 * The area's data: its OpenStreetMap snapshot (import a local file, or download from the Overpass API after an
 * explicit confirmation; a snapshot is never overwritten), scene builds (scripts/build_dataset.py in the background,
 * one at a time, followed on the event stream with its real state and log tail) and the built variants.
 */
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Box, CloudDownload, FileUp, LoaderCircle } from '@lucide/vue'
import { computed, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import StateBlock from '@/components/StateBlock.vue'
import Toggle from '@/components/Toggle.vue'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import FileField from '@/features/data/FileField.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, isActive, keys, type Build, type OsmFormat } from '@/features/study-area/api'
import BuildCard from '@/features/study-area/BuildCard.vue'
import { useStudyAreaData } from '@/features/study-area/data'
import IssueList from '@/features/study-area/IssueList.vue'
import LiveField from '@/features/study-area/LiveField.vue'
import { useUiStore } from '@/stores/ui'
import { useStudyAreaStore } from '@/features/study-area/store'
import { stamp } from '@/lib/format'

const { t } = useI18n()
const d = useStudyAreaData()
const store = useStudyAreaStore()
const ui = useUiStore()
const qc = useQueryClient()
const name = d.areaName

const snapshot = useQuery({
  queryKey: computed(() => keys.snapshot(name.value)),
  queryFn: ({ signal }) => areaApi.snapshot(name.value, signal).catch((e) => (e instanceof ApiError && e.status === 404 ? null : Promise.reject(e))),
  enabled: computed(() => !!name.value),
})
const download = useQuery({
  queryKey: computed(() => [...keys.snapshot(name.value), 'download']),
  queryFn: ({ signal }) => areaApi.downloadStatus(name.value, signal),
  enabled: computed(() => !!name.value && !snapshot.data.value),
  refetchInterval: 1000,
  retry: false,
})
const candidates = useQuery({
  queryKey: computed(() => [...keys.snapshot(name.value), 'compatible']),
  queryFn: ({ signal }) => areaApi.compatibleSnapshots(name.value, signal),
  enabled: computed(() => !!name.value && snapshot.isSuccess.value && !snapshot.data.value),
  retry: false,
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
const formats = computed(() => (['overpass_json', 'osm_xml'] as const).map((f) => ({ value: f, label: t(`studyArea.dataset.formats.${f}`) })))
const file = shallowRef<File | null>(null)
const busy = ref<'upload' | 'fetch' | 'reuse' | 'build' | null>(null)
const phase = computed(() => download.data.value?.phase ?? 'idle')
const acquiring = computed(() => phase.value !== 'idle' || busy.value === 'fetch')
const cancellable = computed(() => phase.value === 'downloading' || phase.value === 'validating')
const failure = shallowRef<unknown>(null)
const confirmFetch = ref(false)
const lastWarnings = shallowRef<{ code: string; message: string; details: Record<string, unknown> }[]>([])

function picked(f: File | null): void {
  file.value = f
  if (f && /\.osm$/i.test(f.name)) format.value = 'osm_xml'
  if (f && /\.json$/i.test(f.name)) format.value = 'overpass_json'
}

async function refresh(): Promise<void> {
  await qc.invalidateQueries({ queryKey: keys.areas() })
}

async function act(kind: 'upload' | 'fetch' | 'reuse', run: () => Promise<{ warnings?: typeof lastWarnings.value }>): Promise<void> {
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
    void download.refetch()
  }
}
const upload = () => file.value && act('upload', () => areaApi.upload(name.value, file.value!, format.value))
async function fetchOnline(): Promise<void> {
  confirmFetch.value = false
  await act('fetch', () => areaApi.fetch(name.value))
}
const reuse = (source: string) => act('reuse', () => areaApi.reuseSnapshot(name.value, source))
async function cancel(): Promise<void> {
  try {
    await areaApi.cancelDownload(name.value)
    await download.refetch()
  } catch (e) {
    failure.value = e
  }
}

// ------------------------------------------------------------------ build
const heightModel = ref<string | null>(null)
const seed = ref<number | null>(null)
const includeObservations = ref(true)
const reuseNotice = ref(false)
const cancelPending = ref(false)
const heightDatasets = ref<string[]>([])
const footprints = ref<string[]>([])
const modelOptions = computed(() => [{ value: null, title: t('studyArea.dataset.noModel') }, ...(options.data.value?.height_models ?? []).map((m) => ({ value: m.name, title: ['synthetic_urban', 'synthetic_urban_low', 'synthetic_urban_high'].includes(m.name) ? t(`studyArea.dataset.models.${m.name}`) : m.name, ltr: !m.synthetic }))])
const footprintOptions = computed(() => (options.data.value?.footprint_datasets ?? []).filter((f) => f.available))
const availableHeights = computed(() => (options.data.value?.height_datasets ?? []).filter((f) => f.available))
const running = computed(() => (builds.data.value ?? []).find((b) => isActive(b.state)) ?? null)
function setFootprint(key: string, on: boolean): void {
  footprints.value = on ? [...new Set([...footprints.value, key])] : footprints.value.filter((k) => k !== key)
}
/** why a build cannot start: no snapshot yet, a build running, another write of this panel */
const buildReason = computed(() => {
  if (!snapshot.data.value) return t('studyArea.dataset.needSnapshot')
  if (running.value) return t('studyArea.dataset.buildRunning')
  if (busy.value && busy.value !== 'build') return t('data.common.busy')
  return null
})

async function build(forceNew = false): Promise<void> {
  busy.value = 'build'
  reuseNotice.value = false
  failure.value = null
  try {
    const area = name.value
    const out = await areaApi.startBuild(area, { versioned: true, force_new: forceNew, include_observations: includeObservations.value, height_model: heightModel.value, seed: heightModel.value ? seed.value : null, height_datasets: heightDatasets.value, add_footprints: footprints.value })
    reuseNotice.value = !!out.reused
    if (out.state === 'completed' && name.value === area) {
      await refresh()
      openVariant(out.variant)
    }
    await qc.invalidateQueries({ queryKey: keys.builds(name.value) })
  } catch (e) {
    failure.value = e
  } finally {
    busy.value = null
  }
}

async function cancelScene(): Promise<void> {
  if (!running.value) return
  cancelPending.value = true
  try {
    await areaApi.cancelBuild(running.value.id)
    await qc.invalidateQueries({ queryKey: keys.builds(name.value) })
  } catch (e) {
    failure.value = e
  } finally {
    cancelPending.value = false
  }
}

watch(() => followed.data.value, async (next, old) => {
  if (next?.state === 'completed' && old?.id === next.id && old.state !== 'completed' && next.area === name.value) {
    await refresh()
    if (next.area === name.value) openVariant(next.variant)
  }
})

function failureText(e: unknown): string {
  const i = errorInfo(e)
  if (i.offline) return t('common.offline')
  return `${i.code ?? ''}: ${i.message}`
}
const source = computed(() => {
  const s = snapshot.data.value?.source ?? {}
  if (s.kind === 'reused') return t('studyArea.dataset.fromReused', { name: String(s.snapshot ?? '—') })
  return String(s.kind ?? '') === 'overpass' || snapshot.data.value?.fetched_utc ? t('studyArea.dataset.fromOverpass') : t('studyArea.dataset.fromFile', { name: String(s.filename ?? '—') })
})
const variants = computed(() => d.area.value?.variants ?? [])
function openVariant(v: string): void {
  if (d.area.value && ui.projectId) ui.sceneVersions[JSON.stringify([ui.projectId, d.area.value.name])] = v
  store.selectedBuilding = null
}
</script>

<template>
  <div class="ds">
    <section class="at-sec" aria-labelledby="ds-snap">
      <h3 id="ds-snap" class="at-sec__title">{{ t('studyArea.dataset.snapshot') }}</h3>
      <QueryState :loading="snapshot.isLoading.value" :error="snapshot.error.value" compact @retry="snapshot.refetch()" />
      <template v-if="snapshot.data.value">
        <p class="ds__fact" data-testid="snapshot-present">{{ source }} · <bdi dir="ltr">{{ snapshot.data.value.name }}</bdi></p>
        <dl class="at-rows">
          <div>
            <dt>SHA-256</dt>
            <dd><bdi dir="ltr" class="num">{{ (snapshot.data.value.sha256 ?? '').slice(0, 16) }}…</bdi></dd>
          </div>
          <div>
            <dt>{{ t('studyArea.dataset.recordedAt') }}</dt>
            <dd><bdi dir="ltr" class="num">{{ stamp(snapshot.data.value.fetched_utc ?? snapshot.data.value.imported_utc) }}</bdi></dd>
          </div>
          <template v-if="snapshot.data.value.extent">
            <div><dt>{{ t('studyArea.dataset.rawBuildings') }}</dt><dd>{{ snapshot.data.value.extent.buildings }}</dd></div>
            <div><dt>{{ t('studyArea.dataset.knownHeights') }}</dt><dd>{{ snapshot.data.value.extent.height_tag ?? '—' }}</dd></div>
            <div><dt>{{ t('studyArea.dataset.levelHeights') }}</dt><dd>{{ snapshot.data.value.extent.levels_only ?? '—' }}</dd></div>
            <div><dt>{{ t('studyArea.dataset.missingHeights') }}</dt><dd>{{ snapshot.data.value.extent.missing_heights ?? '—' }}</dd></div>
            <div><dt>{{ t('studyArea.dataset.heightWarnings') }}</dt><dd>{{ snapshot.data.value.extent.height_tag_warnings ?? '—' }}</dd></div>
          </template>
          <div v-if="snapshot.data.value.licence">
            <dt>{{ t('studyArea.dataset.licence') }}</dt>
            <dd><bdi dir="ltr">{{ snapshot.data.value.licence }}</bdi></dd>
          </div>
        </dl>
        <details>
          <summary>{{ t('studyArea.dataset.advanced') }}</summary>
          <dl class="at-rows">
            <div><dt>SHA-256</dt><dd><bdi dir="ltr" style="overflow-wrap: anywhere">{{ snapshot.data.value.sha256 }}</bdi></dd></div>
            <div><dt>{{ t('studyArea.dataset.coverage') }}</dt><dd><bdi dir="ltr">{{ snapshot.data.value.extent?.bounds_west_south_east_north?.join(', ') ?? '—' }}</bdi></dd></div>
            <div><dt>{{ t('studyArea.dataset.osmTimestamp') }}</dt><dd><bdi dir="ltr">{{ stamp(snapshot.data.value.osm_base_utc) }}</bdi></dd></div>
          </dl>
        </details>
        <p class="at-note">{{ t('studyArea.dataset.immutable') }}</p>
      </template>
      <template v-else-if="snapshot.isSuccess.value">
        <StateBlock kind="empty" :title="t('studyArea.dataset.noSnapshotTitle')" :text="t('studyArea.dataset.noSnapshot')" compact plain />
        <div v-if="candidates.data.value?.length" class="ds__opts">
          <p class="at-note">{{ t('studyArea.dataset.compatible') }}</p>
          <button v-for="candidate in candidates.data.value" :key="candidate.name" type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!!busy || acquiring" @click="reuse(candidate.name)">
            {{ t('studyArea.dataset.reuse', { name: candidate.name }) }}
          </button>
        </div>
        <QueryState :loading="candidates.isLoading.value" :error="candidates.error.value" compact @retry="candidates.refetch()" />
        <FileField :label="t('studyArea.dataset.file')" accept=".json,.osm,application/json,application/xml" testid="snapshot-file" @change="picked" />
        <details>
          <summary>{{ t('studyArea.dataset.advanced') }}</summary>
          <Segmented v-model="format" :options="formats" :label="t('studyArea.dataset.format')" size="sm" block testid="snapshot-format" />
        </details>
        <div class="ds__btns">
          <ExplainedAction :reason="file ? null : t('data.common.chooseFirst')">
            <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!file || !!busy || acquiring" :aria-busy="busy === 'upload'" data-testid="snapshot-upload" @click="upload">
              <LoaderCircle v-if="busy === 'upload'" :size="15" class="at-spin" aria-hidden="true" />
              <FileUp v-else :size="15" aria-hidden="true" />{{ t('studyArea.dataset.import') }}
            </button>
          </ExplainedAction>
          <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="!!busy || acquiring" :aria-busy="acquiring" data-testid="snapshot-fetch" @click="confirmFetch = true">
            <LoaderCircle v-if="busy === 'fetch'" :size="15" class="at-spin" aria-hidden="true" />
            <CloudDownload v-else :size="15" aria-hidden="true" />{{ t('studyArea.dataset.fetch') }}
          </button>
        </div>
      </template>
      <div v-if="acquiring" role="status" class="ds__opts" data-testid="download-progress">
        <v-progress-linear indeterminate />
        <p class="at-note">{{ t(`studyArea.dataset.downloadPhase.${phase === 'idle' ? 'downloading' : phase}`) }} · {{ (download.data.value?.bytes ?? 0).toLocaleString('en') }} B</p>
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!cancellable" data-testid="download-cancel" @click="cancel">{{ t('studyArea.dataset.cancelDownload') }}</button>
      </div>
      <IssueList :issues="snapshot.data.value?.warnings ?? lastWarnings" kind="warning" />
    </section>

    <section class="at-sec" aria-labelledby="ds-build">
      <h3 id="ds-build" class="at-sec__title">{{ t('studyArea.dataset.build') }}</h3>
      <div class="ds__field">
        <span class="ds__label">{{ t('studyArea.dataset.heightModel') }}</span>
        <ToolbarSelect v-model="heightModel" :options="modelOptions" :label="t('studyArea.dataset.heightModel')" compact max-width="100%" />
      </div>
      <Toggle v-model="includeObservations" :label="t('studyArea.dataset.includeObservations')" show-label />
      <p class="at-note">{{ t('studyArea.dataset.policyNote') }}</p>
      <details>
        <summary>{{ t('studyArea.dataset.advanced') }}</summary>
        <LiveField v-if="heightModel" v-model="seed" kind="integer" :label="t('studyArea.dataset.seed')" :placeholder="String(options.data.value?.default_seed ?? 42)" testid="build-seed" />
        <Toggle v-for="f in availableHeights" :key="f.key" :model-value="heightDatasets.includes(f.key)" :label="t('studyArea.dataset.useHeightSource', { name: f.name })" show-label @update:model-value="(on: boolean) => heightDatasets = on ? [...heightDatasets, f.key] : heightDatasets.filter((k) => k !== f.key)" />
      </details>
      <p v-if="heightModel" class="at-callout at-callout--warn">{{ t('studyArea.dataset.modelNote') }}</p>
      <div v-if="footprintOptions.length" class="ds__opts">
        <Toggle v-for="f in footprintOptions" :key="f.key" :model-value="footprints.includes(f.key)" :label="t('studyArea.dataset.addFootprints', { name: f.name })" show-label @update:model-value="(on: boolean) => setFootprint(f.key, on)" />
      </div>
      <div class="ds__btns">
        <ExplainedAction :reason="buildReason">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!!buildReason || busy === 'build'" :aria-busy="busy === 'build'" data-testid="build-start" @click="build()">
            <LoaderCircle v-if="busy === 'build'" :size="15" class="at-spin" aria-hidden="true" />
            <Box v-else :size="15" aria-hidden="true" />{{ t('studyArea.dataset.startBuild') }}
          </button>
        </ExplainedAction>
      </div>
      <div class="ds__btns">
        <button v-if="variants.length" type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!!buildReason || !!busy" @click="build(true)">{{ t('studyArea.dataset.rebuild') }}</button>
        <button v-if="running" type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="cancelPending" @click="cancelScene">{{ t('studyArea.dataset.cancelBuild') }}</button>
      </div>
      <p v-if="reuseNotice" class="at-note" role="status">{{ t('studyArea.dataset.reusedBuild') }}</p>
      <p v-if="failure" role="alert" class="at-note at-note--bad" data-testid="dataset-error"><bdi dir="ltr">{{ failureText(failure) }}</bdi></p>
      <BuildCard v-if="followed.data.value ?? latest" :build="(followed.data.value ?? latest)!" />
    </section>

    <section class="at-sec" aria-labelledby="ds-var">
      <h3 id="ds-var" class="at-sec__title">{{ t('studyArea.dataset.variants') }}</h3>
      <p class="at-note">{{ t('studyArea.dataset.versionNote') }}</p>
      <div v-if="d.variant.value" class="ds__btns">
        <!-- 2D/3D is the screen toolbar's view switch (StudyAreaPage.vue); the next step is the Studio -->
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="store.tab = 'data'">{{ t('studyArea.tabs.data') }}</button>
        <RouterLink to="/studio" class="at-btn at-btn--secondary at-btn--sm" data-testid="continue-studio">{{ t('studyArea.dataset.continueStudio') }}</RouterLink>
      </div>
      <StateBlock v-if="!variants.length" kind="empty" :title="t('studyArea.dataset.noVariants')" compact plain />
      <ul v-else class="ds__vars" data-testid="variants">
        <li v-for="v in variants" :key="v">
          <button type="button" class="ds__var" :aria-pressed="d.variant.value === v" @click="openVariant(v)">
            <bdi dir="ltr">{{ v }}</bdi>
            <span v-if="v === d.area.value?.primary_variant" class="at-tag">{{ t('studyArea.defaultVariant') }}</span>
          </button>
        </li>
      </ul>
    </section>

    <v-dialog v-model="confirmFetch" max-width="460" :aria-label="t('studyArea.dataset.fetchTitle')">
      <div class="at-dialog">
        <div class="at-dialog__head"><CloudDownload :size="18" aria-hidden="true" /><h2 class="at-dialog__title">{{ t('studyArea.dataset.fetchTitle') }}</h2></div>
        <p class="at-dialog__text">{{ t('studyArea.dataset.fetchText') }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="confirmFetch = false">{{ t('common.cancel') }}</button>
          <button type="button" class="at-btn at-btn--primary" data-testid="fetch-confirm" @click="fetchOnline">{{ t('studyArea.dataset.fetchConfirm') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.ds {
  display: grid;
}
.ds__fact {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink));
}
.ds__btns {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.ds__field {
  display: grid;
  gap: 4px;
}
.ds__label {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.ds__opts {
  display: grid;
  gap: 4px;
}
.ds__vars {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.ds__var {
  display: flex;
  align-items: center;
  gap: 8px;
  inline-size: 100%;
  min-block-size: 32px;
  padding-inline: 10px;
  border-radius: 8px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
}
.ds__var bdi {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: start;
}
.ds__var:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.ds__var[aria-pressed='true'] {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-selected-bg));
}
</style>
