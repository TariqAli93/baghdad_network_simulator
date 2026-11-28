<script setup lang="ts">
/**
 * The height editor of the selected building (A12): its observation with method class (measured and documented
 * heights are recorded as observed, storey counts and visual estimates as estimated), value, uncertainty, source,
 * note, observer and date. Saving records the observation in the studio database; the scene's recorded height
 * does not change: a new variant is built from the area's observations with "Apply observations". Photos are not
 * stored yet (no upload path in the artifact store).
 */
import { Save, Trash2 } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { errorInfo } from '@/features/projects/util'
import { METHOD_CLASSES, type MethodClass, type Observation, type ObservationValues } from '@/features/study-area/api'
import { useObservationStore } from '@/features/study-area/observations'

const props = defineProps<{ buildingId: string; current: Observation | null; worklistPriority?: string | null; accepted?: string[] | null }>()
const { t } = useI18n()
const editor = useObservationStore()

function blank(): ObservationValues {
  return { method_class: 'measured', height_m: null, storeys: null, uncertainty_m: null, source: '', note: '', observer: '', observed_at: new Date().toISOString().slice(0, 10) }
}
const form = ref<ObservationValues>(blank())
watch(
  () => [props.buildingId, props.current?.id, props.current?.revision] as const,
  () => {
    const c = props.current
    form.value = c ? { method_class: c.method_class, height_m: c.height_m, storeys: c.storeys, uncertainty_m: c.uncertainty_m, source: c.source, note: c.note, observer: c.observer, observed_at: c.observed_at } : blank()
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
    <v-text-field v-model="form.source" :label="t('studyArea.observation.source')" :hint="t('studyArea.observation.sourceHint')" persistent-hint density="compact" data-testid="obs-source" />
    <v-text-field v-model="form.observer" :label="t('studyArea.observation.observer')" density="compact" hide-details />
    <v-textarea v-model="form.note" :label="t('studyArea.observation.note')" rows="2" auto-grow density="compact" hide-details />
    <p class="tw:text-2xs tw:text-ink-3">{{ t('studyArea.observation.noPhoto') }}</p>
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
