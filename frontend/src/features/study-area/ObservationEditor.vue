<script setup lang="ts">
/**
 * The height editor of the selected building (A12): its observation with method class (measured and documented
 * heights are recorded as observed, storey counts and visual estimates as estimated), value, uncertainty, source,
 * note, observer and date. Saving records the observation in the studio database; the scene's recorded height
 * does not change: a new variant is built from the area's observations with "Apply observations". A photograph of
 * the building (JPEG or PNG, checked by the server; its EXIF location and other metadata are stripped) can be attached
 * to a saved observation; it is stored as an artifact and never deleted by the studio.
 */
import { ImageMinus, ImagePlus, Save, Trash2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { errorInfo } from '@/features/projects/util'
import { areaApi, keys, METHOD_CLASSES, type MethodClass, type Observation, type ObservationValues } from '@/features/study-area/api'
import { useObservationStore } from '@/features/study-area/observations'

const props = defineProps<{ buildingId: string; current: Observation | null; worklistPriority?: string | null; accepted?: string[] | null }>()
const { t } = useI18n()
const editor = useObservationStore()

function blank(): ObservationValues {
  return { method_class: 'measured', height_m: null, storeys: null, uncertainty_m: null, method: '', source: '', note: '', observer: '', observed_at: new Date().toISOString().slice(0, 10) }
}
const form = ref<ObservationValues>(blank())
watch(
  () => [props.buildingId, props.current?.id, props.current?.revision] as const,
  () => {
    const c = props.current
    form.value = c ? { method_class: c.method_class, height_m: c.height_m, storeys: c.storeys, uncertainty_m: c.uncertainty_m, method: c.method ?? '', source: c.source, note: c.note, observer: c.observer, observed_at: c.observed_at } : blank()
  },
  { immediate: true },
)

const saving = ref(false)
const failure = ref<unknown>(null)
const category = computed(() => (form.value.method_class === 'measured' || form.value.method_class === 'documented' ? 'observed' : 'estimated'))
const needsStoreys = computed(() => form.value.method_class === 'storey_count')
const accepts = computed(() => !props.accepted || props.accepted.includes(form.value.method_class))
const methodItems = computed(() => METHOD_CLASSES.map((m) => ({ value: m, title: t(`studyArea.observation.methods.${m}`) })))
const valid = computed(() => {
  const f = form.value
  const h = f.height_m
  return (typeof h === 'number' && h > 0) || (needsStoreys.value && typeof f.storeys === 'number' && f.storeys >= 1)
})

function clean(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}
async function save(): Promise<void> {
  saving.value = true
  failure.value = null
  try {
    const f = form.value
    await editor.save(props.buildingId, { ...f, height_m: clean(f.height_m), storeys: clean(f.storeys), uncertainty_m: clean(f.uncertainty_m), method_class: f.method_class as MethodClass }, props.current)
  } catch (e) {
    failure.value = e
  } finally {
    saving.value = false
  }
}
async function remove(): Promise<void> {
  if (!props.current) return
  saving.value = true
  failure.value = null
  try {
    await editor.remove(props.buildingId, props.current)
  } catch (e) {
    failure.value = e
  } finally {
    saving.value = false
  }
}
// ------------------------------------------------------------------ the photograph (A12)
const qc = useQueryClient()
const photoBusy = ref(false)
const photoUrl = computed(() => (props.current?.photo_artifact_id ? `/api/v1/artifacts/${encodeURIComponent(props.current.photo_artifact_id)}` : null))
async function photoChange(fn: (c: Observation) => Promise<Observation>): Promise<void> {
  const c = props.current
  if (!c) return
  photoBusy.value = true
  failure.value = null
  try {
    await fn(c)
    await qc.invalidateQueries({ queryKey: keys.observations(c.area) })
  } catch (e) {
    failure.value = e
  } finally {
    photoBusy.value = false
  }
}
function onPhoto(e: Event): void {
  const input = e.target as HTMLInputElement
  const f = input.files?.[0]
  input.value = ''
  if (f) void photoChange((c) => areaApi.attachPhoto(c.area, c.id, c.revision, f))
}
const removePhoto = () => photoChange((c) => areaApi.detachPhoto(c.area, c.id, c.revision))

function failureText(e: unknown): string {
  const i = errorInfo(e)
  return i.offline ? t('common.offline') : `${i.code ?? ''}: ${i.message}`
}
</script>

<template>
  <section class="tw:mt-4 tw:grid tw:gap-2" :aria-label="t('studyArea.observation.title')" data-testid="observation-editor">
    <h3 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('studyArea.observation.title') }}</h3>
    <p v-if="current" class="tw:text-2xs tw:text-ink-3">
      {{ t('studyArea.observation.recorded', { status: t(`studyArea.observation.status.${current.status}`, current.status), rev: current.revision }) }}
    </p>
    <p v-if="worklistPriority" class="tw:text-2xs tw:text-warn">{{ t('studyArea.observation.listed', { p: worklistPriority, methods: (accepted ?? []).map((m) => t(`studyArea.observation.methods.${m}`)).join(', ') }) }}</p>
    <v-select v-model="form.method_class" :items="methodItems" :label="t('studyArea.observation.method')" density="compact" hide-details data-testid="obs-method" />
    <p class="tw:text-2xs tw:text-ink-3">{{ t(`studyArea.observation.recordedAs.${category}`) }}</p>
    <p v-if="!accepts" class="tw:text-2xs tw:text-warn">{{ t('studyArea.observation.notAccepted') }}</p>
    <div class="tw:grid tw:grid-cols-2 tw:gap-2">
      <v-text-field v-model.number="form.height_m" type="number" step="0.1" min="0" :label="t('studyArea.observation.height')" suffix="m" density="compact" hide-details data-testid="obs-height" />
      <v-text-field v-model.number="form.storeys" type="number" step="1" min="1" :label="t('studyArea.observation.storeys')" density="compact" hide-details data-testid="obs-storeys" />
      <v-text-field v-model.number="form.uncertainty_m" type="number" step="0.1" min="0" :label="t('studyArea.observation.uncertainty')" suffix="m" density="compact" hide-details />
      <v-text-field v-model="form.observed_at" type="date" :label="t('studyArea.observation.date')" density="compact" hide-details />
    </div>
    <v-text-field v-model="form.method" :label="t('studyArea.observation.howMeasured')" :hint="t('studyArea.observation.howMeasuredHint')" persistent-hint density="compact" data-testid="obs-how" />
    <v-text-field v-model="form.source" :label="t('studyArea.observation.source')" :hint="t('studyArea.observation.sourceHint')" persistent-hint density="compact" data-testid="obs-source" />
    <v-text-field v-model="form.observer" :label="t('studyArea.observation.observer')" density="compact" hide-details />
    <v-textarea v-model="form.note" :label="t('studyArea.observation.note')" rows="2" auto-grow density="compact" hide-details />
    <div class="tw:grid tw:gap-1" data-testid="obs-photo">
      <span class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observation.photo') }}</span>
      <img v-if="photoUrl" :src="photoUrl" :alt="t('studyArea.observation.photoAlt', { building: buildingId })" class="photo" data-testid="obs-photo-img" />
      <p v-if="!current" class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observation.photoAfterSave') }}</p>
      <div v-else class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
        <label class="tw:inline-flex tw:cursor-pointer tw:items-center tw:gap-1 tw:text-2xs tw:text-primary">
          <ImagePlus :size="14" />{{ photoUrl ? t('studyArea.observation.photoReplace') : t('studyArea.observation.photoAdd') }}
          <input type="file" accept="image/jpeg,image/png" class="tw:sr-only" :disabled="photoBusy" data-testid="obs-photo-file" @change="onPhoto" />
        </label>
        <v-btn v-if="photoUrl" size="x-small" variant="text" :prepend-icon="ImageMinus" :disabled="photoBusy" data-testid="obs-photo-remove" @click="removePhoto">{{ t('studyArea.observation.photoRemove') }}</v-btn>
        <v-progress-circular v-if="photoBusy" indeterminate size="14" width="2" />
      </div>
      <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observation.photoNote') }}</p>
    </div>
    <div class="tw:flex tw:items-center tw:gap-2">
      <v-btn color="primary" size="small" :disabled="!valid || saving" :loading="saving" data-testid="obs-save" @click="save">
        <Save :size="14" class="tw:me-1" />{{ current ? t('studyArea.observation.update') : t('studyArea.observation.save') }}
      </v-btn>
      <v-btn v-if="current" size="small" variant="text" :disabled="saving" data-testid="obs-remove" @click="remove"><Trash2 :size="14" class="tw:me-1" />{{ t('studyArea.observation.remove') }}</v-btn>
    </div>
    <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observation.sceneUnchanged') }}</p>
    <p v-if="failure" role="alert" class="tw:text-2xs tw:text-bad"><bdi dir="ltr" class="mono">{{ failureText(failure) }}</bdi></p>
  </section>
</template>

<style scoped>
.photo {
  max-inline-size: 100%;
  max-block-size: 12rem;
  object-fit: contain;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 4px;
}
</style>
