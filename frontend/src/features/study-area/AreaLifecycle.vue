<script setup lang="ts">
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { request } from '@/api/http'
import { keys } from '@/features/study-area/api'
import { useStudyAreaStore } from '@/features/study-area/store'
import { useUiStore } from '@/stores/ui'

interface Area {
  id: string
  name: string
  display_name: string
  description: string
  revision: number
  lifecycle: 'active' | 'archived'
  receiver_area_m: [number, number]
  center_lat: number
  center_lon: number
  margin_m: number
  revised_from: string | null
}
interface Dependencies {
  scenes: string[]
  datasets: string[]
  experiments: { id: string; name: string }[]
  results: { id: string; name: string }[]
  experiment_files: string[]
  result_files: string[]
  jobs: string[]
  observations: number
  snapshot: boolean
  shared: boolean
  related_areas: string[]
  unreadable: string[]
  can_delete: boolean
}
const { t } = useI18n()
const ui = useUiStore()
const store = useStudyAreaStore()
const qc = useQueryClient()
const opened = ref(false)
const selected = ref('')
const busy = ref(false)
const failure = ref('')
const display = ref('')
const description = ref('')
const name = ref('')
const confirm = ref('')
const lat = ref(0)
const lon = ref(0)
const width = ref(0)
const height = ref(0)
const margin = ref(0)
const prefix = computed(() => '/api/v1/projects/' + encodeURIComponent(ui.projectId ?? '') + '/areas')
const listing = useQuery({
  queryKey: computed(() => ['api', 'v1', 'projects', ui.projectId, 'managed-areas']),
  queryFn: ({ signal }) => request<Area[]>({ url: prefix.value, method: 'GET', signal }),
  enabled: computed(() => !!ui.projectId && opened.value),
})
const area = computed(() => listing.data.value?.find((a) => a.id === selected.value))
const dependencies = useQuery({
  queryKey: computed(() => ['api', 'v1', 'projects', ui.projectId, 'area-dependencies', selected.value]),
  queryFn: ({ signal }) => request<Dependencies>({ url: prefix.value + '/' + selected.value + '/dependencies', method: 'GET', signal }),
  enabled: computed(() => opened.value && !!area.value),
})
watch(area, (a) => {
  if (!a) return
  display.value = a.display_name
  description.value = a.description
  name.value = ''
  confirm.value = ''
  lat.value = a.center_lat
  lon.value = a.center_lon
  width.value = a.receiver_area_m[0]
  height.value = a.receiver_area_m[1]
  margin.value = a.margin_m
})
watch(() => ui.projectId, () => { opened.value = false; selected.value = ''; failure.value = '' })
function open(): void {
  opened.value = true
  selected.value = listing.data.value?.find((a) => a.name === ui.activeArea)?.id ?? ''
}
watch(() => listing.data.value, (rows) => {
  if (!selected.value) selected.value = rows?.find((a) => a.name === ui.activeArea)?.id ?? rows?.[0]?.id ?? ''
})
async function act(action: 'edit' | 'archive' | 'restore' | 'delete' | 'duplicate' | 'revise'): Promise<void> {
  const a = area.value
  const project = ui.projectId
  if (!a || !project || busy.value) return
  busy.value = true
  failure.value = ''
  const url = prefix.value + '/' + a.id
  try {
    const meta = { revision: a.revision, display_name: display.value, description: description.value }
    const out = await request<Area>({
      url: action === 'edit' ? url : url + (action === 'duplicate' || action === 'revise' ? '/' : '/lifecycle/') + action,
      method: action === 'edit' ? 'PATCH' : 'POST',
      data: action === 'edit' ? meta : action === 'duplicate' || action === 'revise' ? {
        ...meta, name: name.value, margin_m: margin.value,
        shape: { kind: 'rectangle', center: [lon.value, lat.value], width_m: width.value, height_m: height.value },
      } : { revision: a.revision, confirm: confirm.value },
    })
    await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })
    await qc.invalidateQueries({ queryKey: keys.areas() })
    if (ui.projectId !== project) return
    if (action === 'duplicate' || action === 'revise') {
      selected.value = out.id
      ui.activeArea = out.name
      store.selectedBuilding = null
      store.tab = 'dataset'
    } else if ((action === 'archive' || action === 'delete') && ui.activeArea === a.name) {
      ui.activeArea = null
      store.selectedBuilding = null
    }
    if (action === 'delete') selected.value = ''
  } catch (e) {
    failure.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}
function activate(): void {
  if (area.value?.lifecycle !== 'active') return
  ui.activeArea = area.value.name
  store.selectedBuilding = null
  opened.value = false
}
</script>

<template>
  <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="area-manage" @click="open">{{ t('studyArea.manage.title') }}</button>
  <v-dialog v-model="opened" max-width="620">
    <div class="at-dialog al" data-testid="area-manage-dialog">
      <h2>{{ t('studyArea.manage.title') }}</h2>
      <p v-if="listing.isLoading.value">{{ t('studyArea.manage.loading') }}</p>
      <p v-if="listing.isError.value" role="alert">{{ String(listing.error.value) }}</p>
      <label>{{ t('studyArea.area') }}
        <select v-model="selected" :disabled="busy">
          <option v-for="a in listing.data.value" :key="a.id" :value="a.id">{{ a.display_name }} · {{ t('studyArea.manage.' + a.lifecycle) }}</option>
        </select>
      </label>
      <template v-if="area">
        <p class="at-note"><bdi dir="ltr">{{ area.name }}</bdi> · {{ t('studyArea.manage.revision') }} {{ area.revision }}</p>
        <label>{{ t('studyArea.manage.name') }}<input v-model="display" :disabled="busy || area.lifecycle !== 'active'" /></label>
        <label>{{ t('studyArea.manage.description') }}<textarea v-model="description" :disabled="busy || area.lifecycle !== 'active'" /></label>
        <div v-if="area.lifecycle === 'active'" class="al-actions">
          <button class="at-btn at-btn--primary at-btn--sm" :disabled="busy || !display.trim()" @click="act('edit')">{{ t('studyArea.manage.save') }}</button>
          <button class="at-btn at-btn--secondary at-btn--sm" :disabled="busy" @click="activate">{{ t('studyArea.manage.activate') }}</button>
          <button class="at-btn at-btn--secondary at-btn--sm" :disabled="busy" @click="act('archive')">{{ t('studyArea.manage.archive') }}</button>
        </div>
        <button v-else class="at-btn at-btn--secondary at-btn--sm" :disabled="busy" @click="act('restore')">{{ t('studyArea.manage.restore') }}</button>
        <details v-if="area.lifecycle === 'active'" data-testid="area-geometry">
          <summary>{{ t('studyArea.manage.geometry') }}</summary>
          <p class="at-note">{{ t('studyArea.manage.revisionNote') }}</p>
          <label>{{ t('studyArea.manage.newKey') }}<input v-model="name" placeholder="area_revision_2" dir="ltr" :disabled="busy" data-testid="area-new-key" /></label>
          <div class="al-grid">
            <label>{{ t('studyArea.manage.lat') }}<input v-model.number="lat" type="number" step="any" dir="ltr" data-testid="area-geom-lat" /></label>
            <label>{{ t('studyArea.manage.lon') }}<input v-model.number="lon" type="number" step="any" dir="ltr" data-testid="area-geom-lon" /></label>
            <label>{{ t('studyArea.manage.width') }}<input v-model.number="width" type="number" dir="ltr" data-testid="area-geom-width" /></label>
            <label>{{ t('studyArea.manage.height') }}<input v-model.number="height" type="number" dir="ltr" data-testid="area-geom-height" /></label>
            <label>{{ t('studyArea.manage.margin') }} (m)<input v-model.number="margin" type="number" dir="ltr" data-testid="area-geom-margin" /></label>
          </div>
          <div class="al-actions">
            <button class="at-btn at-btn--secondary at-btn--sm" :disabled="busy || !name.trim()" data-testid="area-duplicate" @click="act('duplicate')">{{ t('studyArea.manage.duplicate') }}</button>
            <button class="at-btn at-btn--primary at-btn--sm" :disabled="busy || !name.trim()" data-testid="area-revise" @click="act('revise')">{{ t('studyArea.manage.revise') }}</button>
          </div>
        </details>
        <section v-if="dependencies.data.value">
          <h3>{{ t('studyArea.manage.references') }}</h3>
          <p>{{ t('studyArea.manage.scenes') }}: {{ dependencies.data.value.scenes.length }} · {{ t('studyArea.manage.experiments') }}: {{ dependencies.data.value.experiments.length }} · {{ t('studyArea.manage.results') }}: {{ dependencies.data.value.results.length }}</p>
          <details>
            <summary>{{ t('studyArea.manage.details') }}</summary>
            <ul>
              <li v-for="v in dependencies.data.value.scenes" :key="'s'+v">{{ v }}</li>
              <li v-for="v in dependencies.data.value.experiments" :key="v.id">{{ v.name }}</li>
              <li v-for="v in dependencies.data.value.results" :key="v.id">{{ v.name }}</li>
              <li v-for="v in dependencies.data.value.result_files" :key="v">{{ v }}</li>
              <li v-for="v in dependencies.data.value.experiment_files" :key="v">{{ v }}</li>
            </ul>
          </details>
          <p v-if="!dependencies.data.value.can_delete" class="at-note">{{ t('studyArea.manage.protected') }}</p>
          <template v-else>
            <label>{{ t('studyArea.manage.confirm') }}<input v-model="confirm" :placeholder="area.name" /></label>
            <button class="at-btn at-btn--secondary at-btn--sm" :disabled="busy || confirm !== area.name" @click="act('delete')">{{ t('studyArea.manage.delete') }}</button>
          </template>
        </section>
      </template>
      <p v-if="failure" role="alert">{{ failure }}</p>
      <button class="at-btn at-btn--quiet" @click="opened = false">{{ t('common.cancel') }}</button>
    </div>
  </v-dialog>
</template>

<style scoped>
.al { display: grid; gap: 12px; max-height: 85vh; overflow: auto; }
.al label { display: grid; gap: 4px; font-size: 0.85rem; }
.al input, .al select, .al textarea { border: 1px solid rgb(var(--v-theme-border)); border-radius: 6px; padding: 8px; width: 100%; color: inherit; }
.al-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
.al-actions { display: flex; gap: 8px; flex-wrap: wrap; }
</style>
