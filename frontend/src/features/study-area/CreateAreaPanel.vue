<script setup lang="ts">
/**
 * New study area: from the selected drawn outline or from a centre and size typed in (the keyboard alternative to
 * drawing). The backend's proposal is asked for as the form changes (live validation, A6) and shown before
 * anything is saved: the simulated area is the outline's enclosing rectangle W × H m (the core's study area is a
 * rectangle); the outline is kept for display only. "Create" appends the area to configs/study_area.yaml.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { LoaderCircle, MapPinPlus } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Qty from '@/components/Qty.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, keys, type AreaIssue, type AreaProposal, type ShapeInput } from '@/features/study-area/api'
import type { ValidationInput } from '@/features/study-area/geometry'
import IssueList from '@/features/study-area/IssueList.vue'
import { createAreaReason } from '@/features/study-area/reasons'
import { copiedFrom, useStudyAreaStore } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{ outline: ValidationInput | null }>()
const emit = defineEmits<{ preview: [p: AreaProposal | null]; created: [name: string] }>()
const { t, te } = useI18n()
const store = useStudyAreaStore()
const ui = useUiStore()
const qc = useQueryClient()

const proposal = shallowRef<AreaProposal | null>(null)
const checking = ref(false)
const failure = shallowRef<unknown>(null)
const saving = ref(false)
const refused = shallowRef<AreaIssue[]>([])

const shape = computed<ShapeInput | null>(() => {
  if (store.createFrom === 'outline') return props.outline
  const n = store.numeric
  if (![n.lat, n.lon, n.width_m, n.height_m].every((v) => typeof v === 'number' && Number.isFinite(v))) return null
  return { kind: 'rectangle', center: [n.lon, n.lat], width_m: n.width_m, height_m: n.height_m }
})

let timer: ReturnType<typeof setTimeout> | null = null
let controller: AbortController | null = null
function ask(): void {
  if (timer) clearTimeout(timer)
  timer = setTimeout(run, 300)
}
async function run(): Promise<void> {
  controller?.abort()
  refused.value = []
  const s = shape.value
  if (!s) {
    proposal.value = null
    emit('preview', null)
    return
  }
  const c = new AbortController()
  controller = c
  checking.value = true
  try {
    const p = await areaApi.propose({ name: store.newName || null, shape: s, margin_m: Number(store.margin), description: store.newDescription }, c.signal)
    if (controller !== c) return
    proposal.value = p
    failure.value = null
    emit('preview', p)
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return
    if (controller === c) failure.value = e
  } finally {
    if (controller === c) checking.value = false
  }
}
watch([shape, () => store.margin, () => store.newName, () => store.newDescription], ask, { deep: true, immediate: true })
onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
  controller?.abort()
  emit('preview', null)
})

const canCreate = computed(() => !!proposal.value?.valid && !!store.newName && !saving.value && !checking.value)
/** the study area this one copies, while the form still holds its boundary unchanged */
const copyOf = computed(() => copiedFrom(store.copySource, { createFrom: store.createFrom, numeric: store.numeric, margin: store.margin }))
const createReason = computed(() =>
  createAreaReason({ saving: saving.value, checking: checking.value, name: store.newName, shape: !!shape.value, proposal: proposal.value }, t),
)

// opened from another screen (Projects › New project, New project with this boundary): bring the form into view
const section = ref<HTMLElement | null>(null)
async function reveal(): Promise<void> {
  await nextTick()
  section.value?.scrollIntoView({ block: 'nearest' })
  section.value?.querySelector<HTMLInputElement>('[data-testid="new-name"] input')?.focus()
}
function onRequest(): void {
  if (!store.createPending) return
  store.createPending = false
  void reveal()
}
onMounted(onRequest)
watch(() => store.createPending, onRequest)

async function create(): Promise<void> {
  const s = shape.value
  if (!s || !store.newName) return
  saving.value = true
  failure.value = null
  refused.value = []
  try {
    const out = await areaApi.create({ name: store.newName, shape: s, margin_m: Number(store.margin), description: store.newDescription, copied_from: copyOf.value })
    await qc.invalidateQueries({ queryKey: keys.areas() })
    ui.activeProject = out.name
    store.newName = ''
    store.newDescription = ''
    store.copySource = null
    emit('created', out.name)
  } catch (e) {
    if (e instanceof ApiError && e.code === 'area_refused') {
      const p = (e.details.proposal ?? null) as AreaProposal | null
      refused.value = p?.errors ?? []
    } else {
      failure.value = e
    }
  } finally {
    saving.value = false
  }
}

const num = (v: number | null | undefined, d = 0) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—')
function failureText(e: unknown): string {
  const i = errorInfo(e)
  if (i.offline) return t('common.offline')
  // config_busy, config_changed: translated like the proposal's issues
  return i.code && te(`studyArea.issues.${i.code}`) ? t(`studyArea.issues.${i.code}`) : `${i.code ?? ''} ${i.message}`
}
</script>

<template>
  <section ref="section" class="tw:grid tw:gap-2 tw:border-t tw:border-line tw:px-3 tw:py-2.5" :aria-label="t('studyArea.create.title')" data-testid="create-area-panel">
    <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.create.title') }}</h3>

    <v-btn-toggle v-model="store.createFrom" mandatory density="compact" class="tw:self-start" :aria-label="t('studyArea.create.from')">
      <v-btn value="numeric" size="small" data-testid="create-from-numeric">{{ t('studyArea.create.fromNumeric') }}</v-btn>
      <v-btn value="outline" size="small" :disabled="!outline" data-testid="create-from-outline">{{ t('studyArea.create.fromOutline') }}</v-btn>
    </v-btn-toggle>

    <div v-if="store.createFrom === 'numeric'" class="grid2">
      <v-text-field v-model.number="store.numeric.lat" type="number" step="0.0001" :label="t('studyArea.create.lat')" density="compact" hide-details data-testid="num-lat" />
      <v-text-field v-model.number="store.numeric.lon" type="number" step="0.0001" :label="t('studyArea.create.lon')" density="compact" hide-details data-testid="num-lon" />
      <v-text-field v-model.number="store.numeric.width_m" type="number" step="10" :label="t('studyArea.create.width')" suffix="m" density="compact" hide-details data-testid="num-width" />
      <v-text-field v-model.number="store.numeric.height_m" type="number" step="10" :label="t('studyArea.create.height')" suffix="m" density="compact" hide-details data-testid="num-height" />
    </div>
    <p v-else-if="!outline" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.create.selectOutline') }}</p>

    <div class="grid2">
      <v-text-field v-model="store.newName" :label="t('studyArea.create.name')" :hint="t('studyArea.create.nameHint')" persistent-hint density="compact" spellcheck="false" dir="ltr" data-testid="new-name" />
      <v-text-field v-model.number="store.margin" type="number" step="10" :label="t('studyArea.create.margin')" suffix="m" density="compact" hide-details data-testid="new-margin" />
    </div>
    <v-text-field v-model="store.newDescription" :label="t('studyArea.create.description')" density="compact" hide-details />

    <div class="tw:rounded-control tw:border tw:border-line tw:px-2 tw:py-1.5" data-testid="proposal" aria-live="polite">
      <p v-if="checking" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-2xs tw:text-ink-3" role="status"><LoaderCircle :size="12" class="spin" aria-hidden="true" />{{ t('studyArea.create.checking') }}</p>
      <template v-else-if="proposal?.rectangle">
        <p class="tw:text-xs tw:text-ink" data-testid="proposal-rectangle">
          {{ t('studyArea.create.rectangle') }}
          <bdi dir="ltr" class="num mono">{{ num(proposal.rectangle.width_m, 1) }} × {{ num(proposal.rectangle.height_m, 1) }} m</bdi>
          (<Qty :value="num(proposal.rectangle.area_km2, 3)" unit="km²" />)
        </p>
        <p class="tw:text-2xs tw:text-ink-3">
          {{ t('studyArea.create.centre') }}
          <bdi dir="ltr" class="num mono">{{ num(proposal.rectangle.center_lat, 6) }}°N {{ num(proposal.rectangle.center_lon, 6) }}°E</bdi>
          · {{ t('studyArea.create.withMargin', { m: num(proposal.margin_m) }) }}
        </p>
        <p v-if="proposal.kind !== 'rectangle' || store.createFrom === 'outline'" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.create.outlineOnly') }}</p>
      </template>
      <IssueList v-if="proposal" :issues="proposal.errors" kind="error" class="tw:mt-1" />
      <IssueList v-if="proposal" :issues="proposal.warnings" kind="warning" class="tw:mt-1" />
      <IssueList :issues="refused" kind="error" class="tw:mt-1" />
      <p v-if="failure" role="alert" class="tw:mt-1 tw:text-2xs tw:text-bad">{{ t('studyArea.create.failed') }} <bdi dir="ltr" class="mono">{{ failureText(failure) }}</bdi></p>
      <p v-if="proposal" class="tw:mt-1 tw:text-2xs tw:text-ink-3">
        {{ t('studyArea.create.limits', { min: proposal.limits.min_side_m, max: proposal.limits.max_side_m, km2: proposal.limits.max_km2 }) }}
      </p>
    </div>

    <p v-if="store.copySource" class="tw:text-2xs" :class="copyOf ? 'tw:text-ink-2' : 'tw:text-warn'" data-testid="copy-source">
      {{ copyOf ? t('studyArea.create.copying', { area: store.copySource.name }) : t('studyArea.create.copyEdited', { area: store.copySource.name }) }}
    </p>
    <div class="tw:flex tw:items-center tw:gap-2">
      <ExplainedAction :reason="createReason">
        <v-btn color="primary" size="small" :disabled="!canCreate" :loading="saving" data-testid="create-area" @click="create">
          <MapPinPlus :size="14" class="tw:me-1" />{{ t('studyArea.create.submit') }}
        </v-btn>
      </ExplainedAction>
      <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.create.writes') }}</span>
    </div>
  </section>
</template>

<style scoped>
.grid2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.spin {
  animation: spin 1s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
@media (prefers-reduced-motion: reduce) {
  .spin {
    animation: none;
  }
}
</style>
