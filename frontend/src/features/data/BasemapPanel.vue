<script setup lang="ts">
/** The offline basemap of a study area (A2): prepared only on an explicit, confirmed request (internet), never
 * automatically; an existing archive is never replaced. The state is polled while the download runs. */
import { Map as MapIcon } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { prepareBasemap, useGetBasemap } from '@/api/generated/data/data'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import { formatBytes } from '@/features/reports/exports'

const { t } = useI18n()
const areas = useListStudyAreas({ query: { staleTime: 60_000 } })
const area = ref<string | null>(null)
watch(
  () => areas.data.value,
  (list) => {
    if (list?.length && !area.value) area.value = (list.find((a) => a.role === 'study district') ?? list[0])!.name
  },
  { immediate: true },
)
const options = computed(() => (areas.data.value ?? []).map((a) => ({ value: a.name, title: a.name, ltr: true })))
const state = useGetBasemap({ query: { refetchInterval: (q) => (q.state.data?.state === 'running' ? 2000 : false) } })
const asking = ref(false)
const failure = ref<string | null>(null)

async function start(): Promise<void> {
  asking.value = false
  failure.value = null
  try {
    await prepareBasemap({ area: area.value!, confirm: true })
  } catch (e) {
    failure.value = t('data.common.failed', { message: e instanceof ApiError ? e.message : String(e) })
  }
  await state.refetch()
}
</script>

<template>
  <div class="tw:grid tw:gap-3 tw:text-xs" data-testid="basemap-panel">
    <p class="tw:text-ink-2">{{ t('data.basemap.intro') }}</p>
    <ToolbarSelect v-if="options.length" v-model="area" :options="options" :label="t('data.archives.area')" mono max-width="100%" />
    <div class="tw:flex tw:items-center tw:gap-2">
      <v-btn size="small" variant="outlined" :prepend-icon="MapIcon" :disabled="!area || state.data.value?.state === 'running'" data-testid="basemap-prepare" @click="asking = true">{{ t('data.basemap.prepare') }}</v-btn>
      <span v-if="state.data.value" data-testid="basemap-state">{{ t(`data.basemap.states.${state.data.value.state}`) }}<template v-if="state.data.value.area"> · <bdi dir="ltr" class="mono">{{ state.data.value.area }}</bdi></template></span>
    </div>
    <p v-if="state.data.value?.error" class="tw:text-bad" dir="ltr" lang="en">{{ state.data.value.error }}</p>
    <template v-if="state.data.value?.archives?.length">
      <h3 class="tw:font-semibold tw:text-ink">{{ t('data.basemap.archives') }}</h3>
      <div v-for="a in state.data.value.archives ?? []" :key="String(a.archive)"><bdi dir="ltr" class="mono">{{ a.archive }}</bdi> · <bdi dir="ltr" class="num">{{ formatBytes(Number(a.bytes)) }}</bdi></div>
    </template>
    <p v-if="failure" class="tw:text-bad" role="alert">{{ failure }}</p>
    <v-dialog v-model="asking" max-width="460">
      <v-card :title="t('data.basemap.confirmTitle', { area: area ?? '' })" data-testid="basemap-confirm">
        <v-card-text class="tw:text-xs">{{ t('data.basemap.confirmBody') }}</v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="asking = false">{{ t('data.common.cancel') }}</v-btn><v-btn color="primary" data-testid="basemap-confirm-yes" @click="start">{{ t('data.common.confirm') }}</v-btn></v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
