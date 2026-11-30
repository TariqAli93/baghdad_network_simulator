<script setup lang="ts">
/**
 * The offline basemap of a study area (A2): prepared only on an explicit, confirmed request (internet), never
 * automatically; an existing archive is never replaced. The state is polled while the download runs.
 */
import { CircleCheck, CircleX, LoaderCircle, Map as MapIcon } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { prepareBasemap, useGetBasemap } from '@/api/generated/data/data'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import { ApiError } from '@/api/http'
import ExplainedAction from '@/components/ExplainedAction.vue'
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
const running = computed(() => state.data.value?.state === 'running')
const reason = computed(() => (running.value ? t('data.basemap.states.running') : !area.value ? t('data.archives.chooseArea') : null))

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
  <div class="bm" data-testid="basemap-panel">
    <p class="bm__intro">{{ t('data.basemap.intro') }}</p>
    <ToolbarSelect v-if="options.length" v-model="area" :options="options" :label="t('data.archives.area')" mono max-width="100%" />
    <div class="bm__act">
      <ExplainedAction :reason="reason">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="!!reason" data-testid="basemap-prepare" @click="asking = true">
          <MapIcon :size="15" aria-hidden="true" />{{ t('data.basemap.prepare') }}
        </button>
      </ExplainedAction>
      <span v-if="state.data.value" class="bm__state" :class="`bm__state--${state.data.value.state}`" role="status" data-testid="basemap-state">
        <LoaderCircle v-if="running" :size="14" class="at-spin" aria-hidden="true" />
        <CircleCheck v-else-if="state.data.value.state === 'completed'" :size="14" aria-hidden="true" />
        <CircleX v-else-if="state.data.value.state === 'failed'" :size="14" aria-hidden="true" />
        {{ t(`data.basemap.states.${state.data.value.state}`) }}<template v-if="state.data.value.area"> · <bdi dir="ltr">{{ state.data.value.area }}</bdi></template>
      </span>
    </div>
    <p v-if="state.data.value?.error" class="at-note at-note--bad" dir="ltr" lang="en">{{ state.data.value.error }}</p>
    <section v-if="state.data.value?.archives?.length" class="bm__sec" aria-labelledby="bm-arch">
      <h3 id="bm-arch" class="bm__title">{{ t('data.basemap.archives') }}</h3>
      <ul class="bm__rows">
        <li v-for="a in state.data.value.archives ?? []" :key="String(a.archive)">
          <bdi dir="ltr" class="bm__name">{{ a.archive }}</bdi>
          <bdi dir="ltr" class="num bm__size">{{ formatBytes(Number(a.bytes)) }}</bdi>
        </li>
      </ul>
    </section>
    <p v-if="failure" class="at-note at-note--bad" role="alert">{{ failure }}</p>

    <v-dialog v-model="asking" max-width="480" :aria-label="t('data.basemap.confirmTitle', { area: area ?? '' })">
      <div class="at-dialog" data-testid="basemap-confirm">
        <div class="at-dialog__head"><h2 class="at-dialog__title">{{ t('data.basemap.confirmTitle', { area: area ?? '' }) }}</h2></div>
        <p class="at-dialog__text">{{ t('data.basemap.confirmBody') }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="asking = false">{{ t('data.common.cancel') }}</button>
          <button type="button" class="at-btn at-btn--primary" data-testid="basemap-confirm-yes" @click="start">{{ t('data.basemap.download') }}</button>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<style scoped>
.bm {
  display: grid;
  gap: 12px;
}
.bm__intro {
  max-inline-size: 70ch;
  font-size: 0.875rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
html[lang='ar'] .bm__intro {
  line-height: 1.6;
}
.bm__act {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
}
.bm__state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.bm__state--running {
  color: rgb(var(--v-theme-info));
}
.bm__state--completed {
  color: rgb(var(--v-theme-success));
}
.bm__state--failed {
  color: rgb(var(--v-theme-error));
}
.bm__sec {
  display: grid;
  gap: 6px;
  padding-block-start: 12px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.bm__title {
  font-size: 0.9375rem;
  font-weight: 600;
}
.bm__rows {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}
.bm__rows li {
  display: flex;
  gap: 12px;
  padding-block: 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-size: 0.8125rem;
}
.bm__name {
  flex: 1;
  min-inline-size: 0;
  overflow-wrap: anywhere;
}
.bm__size {
  color: rgb(var(--v-theme-ink-3));
}
</style>
