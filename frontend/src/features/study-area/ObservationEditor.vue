<script setup lang="ts">
/**
 * The height editor of the selected building (A12): its observation with method class (measured and documented
 * heights are recorded as observed, storey counts and visual estimates as estimated), value, uncertainty, source,
 * note, observer and date. Saving records the observation in the studio database; the scene's recorded height
 * does not change: a new variant is built from the area's observations with "Apply observations". A photograph of
 * the building (JPEG or PNG, checked by the server; its EXIF location and other metadata are stripped) can be attached
 * to a saved observation; it is stored as an artifact and never deleted by the studio.
 */
import { ImageMinus, LoaderCircle, Save, Trash2 } from '@lucide/vue'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import ExplainedAction from '@/components/ExplainedAction.vue'
import FileField from '@/features/data/FileField.vue'
import { errorInfo } from '@/features/projects/util'
import { areaApi, keys, METHOD_CLASSES, type MethodClass, type Observation, type ObservationValues } from '@/features/study-area/api'
import LiveField from '@/features/study-area/LiveField.vue'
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
const observedClass = (m: string) => m === 'measured' || m === 'documented'
const category = computed(() => (observedClass(form.value.method_class) ? 'observed' : 'estimated'))
const needsStoreys = computed(() => form.value.method_class === 'storey_count')
const accepts = computed(() => !props.accepted || props.accepted.includes(form.value.method_class))
const valid = computed(() => {
  const f = form.value
  const h = f.height_m
  return (typeof h === 'number' && h > 0) || (needsStoreys.value && typeof f.storeys === 'number' && f.storeys >= 1)
})
const saveReason = computed(() => (valid.value ? null : needsStoreys.value ? t('studyArea.observation.needHeightOrStoreys') : t('studyArea.observation.needHeight')))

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
function onPhoto(f: File | null): void {
  if (f) void photoChange((c) => areaApi.attachPhoto(c.area, c.id, c.revision, f))
}
const removePhoto = () => photoChange((c) => areaApi.detachPhoto(c.area, c.id, c.revision))

function failureText(e: unknown): string {
  const i = errorInfo(e)
  return i.offline ? t('common.offline') : `${i.code ?? ''}: ${i.message}`
}
</script>

<template>
  <section class="oe" aria-labelledby="oe-title" data-testid="observation-editor">
    <h3 id="oe-title" class="oe__title">{{ t('studyArea.observation.title') }}</h3>
    <p v-if="current" class="at-note">{{ t('studyArea.observation.recorded', { status: t(`studyArea.observation.status.${current.status}`, current.status), rev: current.revision }) }}</p>
    <p v-if="worklistPriority" class="at-callout at-callout--warn">
      {{ t('studyArea.observation.listed', { p: worklistPriority, methods: (accepted ?? []).map((m) => t(`studyArea.observation.methods.${m}`)).join(', ') }) }}
    </p>

    <fieldset class="oe__methods" data-testid="obs-method">
      <legend class="oe__label">{{ t('studyArea.observation.method') }}</legend>
      <label v-for="m in METHOD_CLASSES" :key="m" class="oe__method" :class="{ 'oe__method--on': form.method_class === m }">
        <input type="radio" name="obs-method" :value="m" :checked="form.method_class === m" class="oe__radio" @change="form.method_class = m" />
        <span class="oe__mname">{{ t(`studyArea.observation.methods.${m}`) }}</span>
        <span class="oe__mclass">{{ observedClass(m) ? t('studyArea.category.observed') : t('studyArea.category.estimated') }}</span>
      </label>
    </fieldset>
    <p class="at-note">{{ t(`studyArea.observation.recordedAs.${category}`) }}</p>
    <p v-if="!accepts" class="at-note at-note--warn">{{ t('studyArea.observation.notAccepted') }}</p>

    <div class="oe__pair">
      <LiveField v-model="form.height_m" :label="t('studyArea.observation.height')" unit="m" testid="obs-height" />
      <LiveField v-model="form.storeys" kind="integer" :label="t('studyArea.observation.storeys')" testid="obs-storeys" />
      <LiveField v-model="form.uncertainty_m" :label="t('studyArea.observation.uncertainty')" unit="m" testid="obs-uncertainty" />
      <LiveField v-model="form.observed_at" kind="date" :label="t('studyArea.observation.date')" testid="obs-date" />
    </div>
    <LiveField v-model="form.method" kind="text" :label="t('studyArea.observation.howMeasured')" :hint="t('studyArea.observation.howMeasuredHint')" testid="obs-how" />
    <LiveField v-model="form.source" kind="text" :label="t('studyArea.observation.source')" :hint="t('studyArea.observation.sourceHint')" testid="obs-source" />
    <LiveField v-model="form.observer" kind="text" :label="t('studyArea.observation.observer')" autocomplete="name" testid="obs-observer" />
    <LiveField v-model="form.note" kind="multiline" :label="t('studyArea.observation.note')" testid="obs-note" />

    <div class="oe__photo" data-testid="obs-photo">
      <img v-if="photoUrl" :src="photoUrl" :alt="t('studyArea.observation.photoAlt', { building: buildingId })" class="oe__img" data-testid="obs-photo-img" />
      <p v-if="!current" class="at-note">{{ t('studyArea.observation.photo') }}: {{ t('studyArea.observation.photoAfterSave') }}</p>
      <template v-else>
        <FileField :label="photoUrl ? t('studyArea.observation.photoReplace') : t('studyArea.observation.photoAdd')" accept="image/jpeg,image/png" :disabled="photoBusy" clear-after testid="obs-photo-file" @change="onPhoto" />
        <div class="oe__btns">
          <button v-if="photoUrl" type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="photoBusy" data-testid="obs-photo-remove" @click="removePhoto"><ImageMinus :size="15" aria-hidden="true" />{{ t('studyArea.observation.photoRemove') }}</button>
          <span v-if="photoBusy" class="oe__busy" role="status"><LoaderCircle :size="14" class="at-spin" aria-hidden="true" />{{ t('common.loading') }}</span>
        </div>
      </template>
      <p class="at-note">{{ t('studyArea.observation.photoNote') }}</p>
    </div>

    <div class="oe__btns">
      <ExplainedAction :reason="saveReason">
        <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!valid || saving" :aria-busy="saving" data-testid="obs-save" @click="save">
          <LoaderCircle v-if="saving" :size="15" class="at-spin" aria-hidden="true" />
          <Save v-else :size="15" aria-hidden="true" />{{ current ? t('studyArea.observation.update') : t('studyArea.observation.save') }}
        </button>
      </ExplainedAction>
      <button v-if="current" type="button" class="at-btn at-btn--danger at-btn--sm" :disabled="saving" data-testid="obs-remove" @click="remove"><Trash2 :size="15" aria-hidden="true" />{{ t('studyArea.observation.remove') }}</button>
    </div>
    <p class="at-note">{{ t('studyArea.observation.sceneUnchanged') }}</p>
    <p v-if="failure" role="alert" class="at-note at-note--bad"><bdi dir="ltr">{{ failureText(failure) }}</bdi></p>
  </section>
</template>

<style scoped>
.oe {
  display: grid;
  gap: 10px;
}
.oe__title {
  font-size: 0.875rem;
  font-weight: 600;
}
.oe__methods {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  border: 0;
}
.oe__label {
  padding: 0 0 4px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
}
.oe__method {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 32px;
  padding-inline: 8px;
  border-radius: 8px;
  font-size: 0.8125rem;
  cursor: pointer;
}
.oe__method:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.oe__method--on {
  background: rgb(var(--v-theme-selected-bg));
}
.oe__radio {
  inline-size: 16px;
  block-size: 16px;
  margin: 0;
  accent-color: rgb(var(--v-theme-primary));
}
.oe__mname {
  flex: 1;
  color: rgb(var(--v-theme-ink));
}
.oe__method--on .oe__mname {
  font-weight: 600;
}
.oe__mclass {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.oe__pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.oe__photo {
  display: grid;
  gap: 8px;
}
.oe__img {
  max-inline-size: 100%;
  max-block-size: 12rem;
  object-fit: contain;
  justify-self: start;
  border-radius: 8px;
  outline: 1px solid rgba(var(--v-theme-ink), 0.1);
  outline-offset: -1px;
}
.oe__btns {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.oe__busy {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
</style>
