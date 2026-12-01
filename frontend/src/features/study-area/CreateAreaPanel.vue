<script setup lang="ts">
/**
 * New study area: from the selected drawn outline or from a centre and size typed in (the numeric alternative to
 * drawing). The backend's proposal is asked for as the form changes (live validation, A6) and shown before anything is
 * saved: the simulated area is the outline's enclosing rectangle W × H m (the core's study area is a rectangle); the
 * outline is kept for display only. "Create" saves the area in the workspace user-area configuration, recording how it was made
 * (entered, drawn, or copied from another area's boundary while the form still holds it).
 */
import { useQueryClient } from '@tanstack/vue-query'
import { LoaderCircle, MapPinPlus } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/http'
import { areaKey } from '@/features/map/places'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Segmented from '@/components/Segmented.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, keys, type AreaIssue, type AreaProposal, type ShapeInput } from '@/features/study-area/api'
import type { ValidationInput } from '@/features/study-area/geometry'
import IssueList from '@/features/study-area/IssueList.vue'
import LiveField from '@/features/study-area/LiveField.vue'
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
watch(() => store.newDisplayName, (name) => {
  if (name.trim() && !store.newName) store.newName = areaKey(name, crypto.randomUUID().slice(0, 8))
})

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const margin = computed(() => (finite(store.margin) ? store.margin : null))
const shape = computed<ShapeInput | null>(() => {
  if (store.createFrom === 'outline') return props.outline
  const n = store.numeric
  if (!finite(n.lat) || !finite(n.lon) || !finite(n.width_m) || !finite(n.height_m)) return null
  return { kind: 'rectangle', center: [n.lon, n.lat], width_m: n.width_m, height_m: n.height_m }
})
const fromOptions = computed(() => [
  { value: 'numeric' as const, label: t('studyArea.create.fromNumeric') },
  { value: 'outline' as const, label: t('studyArea.create.fromOutline'), disabled: !props.outline, title: props.outline ? undefined : t('studyArea.create.selectOutline') },
])

let timer: ReturnType<typeof setTimeout> | null = null
let controller: AbortController | null = null
let disposed = false
function ask(): void {
  if (timer) clearTimeout(timer)
  controller?.abort()
  controller = null
  proposal.value = null
  failure.value = null
  refused.value = []
  emit('preview', null)
  checking.value = !!shape.value && margin.value !== null
  timer = setTimeout(run, 300)
}
async function run(): Promise<void> {
  controller?.abort()
  refused.value = []
  const s = shape.value
  if (!s || margin.value === null) {
    proposal.value = null
    checking.value = false
    emit('preview', null)
    return
  }
  const c = new AbortController()
  controller = c
  checking.value = true
  try {
    const p = await areaApi.propose({ name: store.newName || null, shape: s, margin_m: margin.value, description: store.newDescription }, c.signal)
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
watch([shape, margin, () => store.newName, () => store.newDescription], ask, { deep: true, immediate: true, flush: 'sync' })
onBeforeUnmount(() => {
  disposed = true
  if (timer) clearTimeout(timer)
  controller?.abort()
  emit('preview', null)
})

const canCreate = computed(() => !!ui.projectId && !!proposal.value?.valid && !!store.newName && !saving.value && !checking.value)
/** the study area this one copies, while the form still holds its boundary unchanged */
const copyOf = computed(() => copiedFrom(store.copySource, { createFrom: store.createFrom, numeric: store.numeric, margin: store.margin }))
const createReason = computed(() =>
  createAreaReason({ saving: saving.value, checking: checking.value, name: store.newName, shape: !!shape.value && margin.value !== null, proposal: proposal.value }, t),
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
  const projectId = ui.projectId
  if (!canCreate.value || !projectId || !s || !store.newName || margin.value === null) return
  saving.value = true
  failure.value = null
  refused.value = []
  try {
    // the new area belongs to the open project (Task 04): its study_areas row is made with it
    const out = await areaApi.create({ name: store.newName, display_name: store.newDisplayName.trim() || null, shape: s, margin_m: margin.value, description: store.newDescription, copied_from: copyOf.value, project_id: projectId })
    await qc.invalidateQueries({ queryKey: keys.areas() })
    await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })      // the project now lists the area
    if (disposed || ui.projectId !== projectId) return
    ui.activeArea = out.name
    store.newName = ''
    store.newDisplayName = ''
    store.newDescription = ''
    store.copySource = null
    emit('created', out.name)
  } catch (e) {
    if (disposed || ui.projectId !== projectId) return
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
  <section ref="section" class="ca" :aria-labelledby="'ca-title'" data-testid="create-area-panel">
    <h3 id="ca-title" class="ca__title">{{ t('studyArea.create.title') }}</h3>

    <Segmented v-model="store.createFrom" :options="fromOptions" :label="t('studyArea.create.from')" size="sm" block testid="create-from" />

    <div v-if="store.createFrom === 'numeric'" class="ca__pair">
      <LiveField v-model="store.numeric.lat" :label="t('studyArea.create.lat')" unit="°N" testid="num-lat" />
      <LiveField v-model="store.numeric.lon" :label="t('studyArea.create.lon')" unit="°E" testid="num-lon" />
      <LiveField v-model="store.numeric.width_m" :label="t('studyArea.create.width')" unit="m" testid="num-width" />
      <LiveField v-model="store.numeric.height_m" :label="t('studyArea.create.height')" unit="m" testid="num-height" />
    </div>
    <p v-else-if="!outline" class="at-note">{{ t('studyArea.create.selectOutline') }}</p>

    <LiveField v-model="store.newDisplayName" kind="text" :label="t('studyArea.create.name')" :hint="t('studyArea.create.displayHint')" testid="new-display-name" />
    <LiveField v-model="store.newName" kind="text" ltr :label="t('studyArea.create.internalKey')" :hint="t('studyArea.create.nameHint')" placeholder="karrada_north" testid="new-name" />
    <LiveField v-model="store.margin" :label="t('studyArea.create.margin')" unit="m" :error="margin === null ? t('studyArea.create.marginNeeded') : null" testid="new-margin" />
    <LiveField v-model="store.newDescription" kind="text" :label="t('studyArea.create.description')" testid="new-description" />

    <div class="ca__proposal" data-testid="proposal" aria-live="polite">
      <p v-if="checking" class="ca__checking" role="status"><LoaderCircle :size="14" class="at-spin" aria-hidden="true" />{{ t('studyArea.create.checking') }}</p>
      <template v-else-if="proposal?.rectangle">
        <p class="ca__rect" data-testid="proposal-rectangle">
          <span class="ca__k">{{ t('studyArea.create.rectangle') }}</span>
          <bdi dir="ltr" class="ca__fig num">{{ num(proposal.rectangle.width_m, 1) }} × {{ num(proposal.rectangle.height_m, 1) }} m</bdi>
          <bdi dir="ltr" class="ca__sub num">{{ num(proposal.rectangle.area_km2, 3) }} km²</bdi>
        </p>
        <p class="ca__sub">
          {{ t('studyArea.create.centre') }} <bdi dir="ltr" class="num">{{ num(proposal.rectangle.center_lat, 6) }}°N {{ num(proposal.rectangle.center_lon, 6) }}°E</bdi>
          · {{ t('studyArea.create.withMargin', { m: num(proposal.margin_m) }) }}
        </p>
        <p v-if="proposal.kind !== 'rectangle' || store.createFrom === 'outline'" class="ca__sub">{{ t('studyArea.create.outlineOnly') }}</p>
      </template>
      <p v-else class="ca__sub">{{ t('studyArea.create.noProposal') }}</p>
      <IssueList v-if="proposal" :issues="proposal.errors" kind="error" />
      <IssueList v-if="proposal" :issues="proposal.warnings" kind="warning" />
      <IssueList :issues="refused" kind="error" />
      <p v-if="failure" role="alert" class="at-note at-note--bad">{{ t('studyArea.create.failed') }} <bdi dir="ltr">{{ failureText(failure) }}</bdi></p>
      <p v-if="proposal" class="ca__sub">{{ t('studyArea.create.limits', { min: proposal.limits.min_side_m, max: proposal.limits.max_side_m, km2: proposal.limits.max_km2 }) }}</p>
    </div>

    <p v-if="store.copySource" class="at-callout" :class="{ 'at-callout--warn': !copyOf }" data-testid="copy-source">
      {{ copyOf ? t('studyArea.create.copying', { area: store.copySource.name }) : t('studyArea.create.copyEdited', { area: store.copySource.name }) }}
    </p>
    <p class="ca__source" data-testid="create-source">{{ store.createFrom === 'outline' ? t('studyArea.create.sourceOutline') : t('studyArea.create.sourceNumeric') }}</p>
    <div class="ca__act">
      <ExplainedAction :reason="createReason">
        <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!canCreate" :aria-busy="saving" data-testid="create-area" @click="create">
          <LoaderCircle v-if="saving" :size="15" class="at-spin" aria-hidden="true" />
          <MapPinPlus v-else :size="15" aria-hidden="true" />{{ t('studyArea.create.submit') }}
        </button>
      </ExplainedAction>
      <span class="at-note">{{ t('studyArea.create.writes') }}</span>
    </div>
  </section>
</template>

<style scoped>
.ca {
  display: grid;
  gap: 12px;
  padding: 16px;
}
.ca__title {
  font-size: 0.875rem;
  font-weight: 600;
}
.ca__pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.ca__proposal {
  display: grid;
  gap: 6px;
  padding: 10px 12px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-variant));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.ca__checking {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.ca__rect {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 10px;
}
.ca__k {
  flex-basis: 100%;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.ca__fig {
  font-family: var(--font-display);
  font-size: 1.375rem;
  font-weight: 600;
  line-height: 1.15;
  color: rgb(var(--v-theme-ink));
}
.ca__source {
  margin: 0;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ca__sub {
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
}
html[lang='ar'] .ca__sub {
  line-height: 1.6;
}
.ca__act {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
}
</style>
