<script setup lang="ts">
/**
 * Outlines drawn in this browser, each with the backend's measurement (POST /api/v1/geometry/validate):
 * validity and reason, area, perimeter, centroid, the UTM zone it was measured in, the server's warnings and the
 * proposed size limits (a proposal, not an approval). Nothing is saved.
 */
import { Box, Circle, CircleCheck, CircleX, CloudDownload, LoaderCircle, Pentagon, RectangleHorizontal, Save, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import PhaseButton from '@/features/projects/PhaseButton.vue'
import { errorInfo } from '@/features/projects/util'
import type { DrawnShape } from '@/features/study-area/store'

defineProps<{ shapes: DrawnShape[]; selected: string | null }>()
const emit = defineEmits<{ select: [id: string]; remove: [id: string]; clear: [] }>()
const { t } = useI18n()

const icons = { polygon: Pentagon, rectangle: RectangleHorizontal, circle: Circle }
const coord = (v: number | null | undefined, d = 5) => (v == null ? '—' : v.toFixed(d))
function failure(e: unknown): string {
  const i = errorInfo(e)
  return i.offline ? t('common.offline') : i.message
}
</script>

<template>
  <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
    <p class="note tw:m-3 tw:mb-2 tw:rounded-control tw:px-2.5 tw:py-2 tw:text-2xs">{{ t('studyArea.draw.note') }}</p>

    <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto tw:px-3">
      <p v-if="!shapes.length" class="tw:py-2 tw:text-xs tw:text-ink-3">{{ t('studyArea.draw.empty') }}</p>
      <ul v-else class="tw:list-none tw:grid tw:gap-1.5 tw:pb-3 tw:ps-0">
        <li v-for="s in shapes" :key="s.id" class="shape tw:rounded-control" :class="{ 'shape--on': selected === s.id }">
          <div class="tw:flex tw:items-center tw:gap-2 tw:px-2 tw:py-1.5">
            <button type="button" class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2 tw:text-start" :aria-pressed="selected === s.id" @click="emit('select', s.id)">
              <component :is="icons[s.kind]" :size="14" class="tw:shrink-0 tw:text-accent" aria-hidden="true" />
              <span class="tw:truncate tw:text-xs tw:font-medium tw:text-ink">{{ t('studyArea.draw.shape', { n: s.n }) }}</span>
              <span class="tw:text-2xs tw:text-ink-3">{{ t(`studyArea.draw.kinds.${s.kind}`) }}</span>
            </button>
            <span v-if="s.pending" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-2xs tw:text-ink-3" role="status">
              <LoaderCircle :size="12" class="spin" aria-hidden="true" />{{ t('studyArea.draw.checking') }}
            </span>
            <span v-else-if="s.result" class="tw:inline-flex tw:items-center tw:gap-1 tw:text-2xs" :class="s.result.valid ? 'tw:text-ok' : 'tw:text-bad'">
              <component :is="s.result.valid ? CircleCheck : CircleX" :size="13" aria-hidden="true" />
              {{ s.result.valid ? t('studyArea.draw.valid') : t('studyArea.draw.invalid') }}
            </span>
            <v-btn icon size="x-small" variant="text" :aria-label="`${t('studyArea.draw.remove')}: ${t('studyArea.draw.shape', { n: s.n })}`" :title="t('studyArea.draw.remove')" @click="emit('remove', s.id)">
              <Trash2 :size="13" />
            </v-btn>
          </div>

          <p v-if="s.error" role="alert" class="tw:border-t tw:border-line tw:px-2 tw:py-1.5 tw:text-2xs tw:text-bad">
            {{ t('studyArea.draw.failed') }} <bdi dir="ltr" class="mono">{{ failure(s.error) }}</bdi>
          </p>

          <div v-else-if="s.result" class="tw:border-t tw:border-line tw:px-2 tw:py-2">
            <p v-if="!s.result.valid && s.result.reason" class="tw:mb-1.5 tw:text-2xs tw:text-bad">
              {{ t('studyArea.draw.reason') }}: <bdi dir="ltr" class="mono">{{ s.result.reason }}</bdi>
            </p>
            <dl class="kv tw:text-2xs">
              <dt>{{ t('studyArea.draw.area') }}</dt>
              <dd><Qty :value="s.result.area_km2.toFixed(3)" unit="km²" /></dd>
              <dt>{{ t('studyArea.draw.perimeter') }}</dt>
              <dd><Qty :value="s.result.perimeter_m.toFixed(0)" unit="m" /></dd>
              <template v-if="s.input && 'radius_m' in s.input">
                <dt>{{ t('studyArea.draw.radius') }}</dt>
                <dd><Qty :value="s.input.radius_m.toFixed(0)" unit="m" /></dd>
              </template>
              <dt>{{ t('studyArea.draw.centroid') }}</dt>
              <dd><bdi dir="ltr" class="num mono">{{ coord(s.result.centroid[1]) }}°N {{ coord(s.result.centroid[0]) }}°E</bdi></dd>
              <dt>{{ t('studyArea.draw.vertices') }}</dt>
              <dd class="num">{{ s.result.vertices }}</dd>
              <dt>{{ t('studyArea.draw.measuredIn') }}</dt>
              <dd><bdi dir="ltr" class="mono">{{ s.result.measured_in }} · UTM {{ s.result.utm_zone }}</bdi></dd>
            </dl>
            <div class="tw:mt-2 tw:text-2xs">
              <span class="tw:text-ink-3">{{ t('studyArea.draw.limits') }}</span>
              <bdi dir="ltr" class="num tw:ms-2 tw:text-ink">{{ s.result.limits.min_km2 ?? '—' }}–{{ s.result.limits.max_km2 ?? '—' }} km²</bdi>
              <span class="tw:block tw:text-ink-3 tw:text-start" dir="ltr" lang="en">{{ s.result.limits_status ?? s.result.limits.status ?? '' }}</span>
            </div>
            <template v-if="s.result.warnings.length">
              <div class="tw:mt-2 tw:text-2xs tw:text-ink-3">{{ t('studyArea.draw.warnings') }}</div>
              <ul class="tw:list-none tw:mt-0.5 tw:grid tw:gap-0.5 tw:ps-0">
                <li v-for="w in s.result.warnings" :key="w" class="warn tw:text-2xs tw:text-warn tw:text-start" dir="ltr" lang="en">{{ w }}</li>
              </ul>
            </template>
          </div>
        </li>
      </ul>
    </div>

    <div class="tw:flex tw:shrink-0 tw:flex-wrap tw:items-center tw:gap-2 tw:border-t tw:border-line tw:px-3 tw:py-2">
      <PhaseButton :label="t('studyArea.draw.fetch')" :phase="3" :icon="CloudDownload" />
      <PhaseButton :label="t('studyArea.draw.build')" :phase="3" :icon="Box" variant="text" />
      <PhaseButton :label="t('studyArea.draw.save')" :phase="3" :icon="Save" variant="text" />
      <v-btn v-if="shapes.length" variant="text" size="small" class="tw:ms-auto" @click="emit('clear')">{{ t('studyArea.draw.clear') }}</v-btn>
    </div>
  </div>
</template>

<style scoped>
/* no Preflight: browsers indent <dd> by default */
dd {
  margin: 0;
}
.note {
  color: rgb(var(--v-theme-ink-2));
  background: rgb(var(--v-theme-warning) / 0.08);
  border: 1px solid rgb(var(--v-theme-warning) / 0.3);
}
.shape {
  border: 1px solid rgb(var(--v-theme-border));
}
.shape--on {
  border-color: rgb(var(--v-theme-primary) / 0.6);
  background: rgb(var(--v-theme-primary) / 0.05);
}
.kv {
  display: grid;
  grid-template-columns: 6.5rem minmax(0, 1fr);
  gap: 3px 10px;
}
.kv dt {
  color: rgb(var(--v-theme-ink-3));
}
.kv dd {
  color: rgb(var(--v-theme-ink));
  min-inline-size: 0;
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
