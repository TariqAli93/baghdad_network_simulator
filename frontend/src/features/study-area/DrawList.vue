<script setup lang="ts">
/**
 * Outlines drawn in this browser (with the pointer or the keyboard), each with the backend's measurement (POST
 * /api/v1/geometry/validate): validity and reason, area, perimeter, centroid, the UTM zone it was measured in, the
 * server's warnings and the proposed size limits (a proposal, not an approval). An outline is saved only as a new study
 * area (its enclosing rectangle), through the form below the list.
 */
import { Circle, CircleCheck, CircleX, LoaderCircle, Pentagon, RectangleHorizontal, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import StateBlock from '@/components/StateBlock.vue'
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
  <div class="dl">
    <p class="at-note">{{ t('studyArea.draw.note') }}</p>
    <StateBlock v-if="!shapes.length" kind="empty" :title="t('studyArea.draw.emptyTitle')" :text="t('studyArea.draw.empty')" compact plain />
    <ul v-else class="dl__list">
      <li v-for="s in shapes" :key="s.id" class="dl__item" :class="{ 'dl__item--on': selected === s.id }">
        <div class="dl__line">
          <button type="button" class="dl__pick" :aria-pressed="selected === s.id" @click="emit('select', s.id)">
            <component :is="icons[s.kind]" :size="15" aria-hidden="true" />
            <span class="dl__name">{{ t('studyArea.draw.shape', { n: s.n }) }}</span>
            <span class="dl__kind">{{ t(`studyArea.draw.kinds.${s.kind}`) }}</span>
          </button>
          <span v-if="s.pending" class="dl__state" role="status"><LoaderCircle :size="13" class="at-spin" aria-hidden="true" />{{ t('studyArea.draw.checking') }}</span>
          <span v-else-if="s.result" class="dl__state" :class="s.result.valid ? 'dl__state--ok' : 'dl__state--bad'">
            <component :is="s.result.valid ? CircleCheck : CircleX" :size="14" aria-hidden="true" />
            {{ s.result.valid ? t('studyArea.draw.valid') : t('studyArea.draw.invalid') }}
          </span>
          <button type="button" class="at-icon at-icon--sm" :aria-label="`${t('studyArea.draw.remove')}: ${t('studyArea.draw.shape', { n: s.n })}`" :title="t('studyArea.draw.remove')" @click="emit('remove', s.id)">
            <Trash2 :size="15" />
          </button>
        </div>

        <p v-if="s.error" role="alert" class="at-note at-note--bad">{{ t('studyArea.draw.failed') }} <bdi dir="ltr">{{ failure(s.error) }}</bdi></p>
        <template v-else-if="s.result">
          <p v-if="!s.result.valid && s.result.reason" class="at-note at-note--bad">
            {{ t('studyArea.draw.reason') }}: <bdi dir="ltr" lang="en">{{ s.result.reason }}</bdi>
          </p>
          <dl class="at-rows dl__facts">
            <div>
              <dt>{{ t('studyArea.draw.area') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ s.result.area_km2.toFixed(3) }} km²</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.draw.perimeter') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ s.result.perimeter_m.toFixed(0) }} m</bdi></dd>
            </div>
            <div v-if="s.input && 'radius_m' in s.input">
              <dt>{{ t('studyArea.draw.radius') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ s.input.radius_m.toFixed(0) }} m</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.draw.centroid') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ coord(s.result.centroid[1]) }}°N {{ coord(s.result.centroid[0]) }}°E</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.draw.vertices') }}</dt>
              <dd class="num">{{ s.result.vertices }}</dd>
            </div>
            <div>
              <dt>{{ t('studyArea.draw.measuredIn') }}</dt>
              <dd><bdi dir="ltr">{{ s.result.measured_in }} · UTM {{ s.result.utm_zone }}</bdi></dd>
            </div>
            <div>
              <dt>{{ t('studyArea.draw.limits') }}</dt>
              <dd>
                <bdi dir="ltr" class="num">{{ s.result.limits.min_km2 ?? '—' }}–{{ s.result.limits.max_km2 ?? '—' }} km²</bdi>
                <span class="dl__rec" dir="ltr" lang="en">{{ s.result.limits_status ?? s.result.limits.status ?? '' }}</span>
              </dd>
            </div>
          </dl>
          <ul v-if="s.result.warnings.length" class="dl__warn" :aria-label="t('studyArea.draw.warnings')">
            <li v-for="w in s.result.warnings" :key="w" dir="ltr" lang="en">{{ w }}</li>
          </ul>
        </template>
      </li>
    </ul>
    <div v-if="shapes.length" class="dl__foot">
      <button type="button" class="at-btn at-btn--danger at-btn--sm" @click="emit('clear')"><Trash2 :size="14" aria-hidden="true" />{{ t('studyArea.draw.clear') }}</button>
    </div>
  </div>
</template>

<style scoped>
.dl {
  display: grid;
  gap: 10px;
  padding: 16px;
}
.dl__list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.dl__item {
  display: grid;
  gap: 8px;
  padding: 8px 10px 10px;
  border-radius: 10px;
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.dl__item--on {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-ink));
}
.dl__line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.dl__pick {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  padding: 2px 4px;
  margin-inline-start: -4px;
  border-radius: 6px;
  text-align: start;
  color: rgb(var(--v-theme-ink));
}
.dl__pick:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.dl__name {
  font-size: 0.875rem;
  font-weight: 600;
}
.dl__kind {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.dl__state {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.dl__state--ok {
  color: rgb(var(--v-theme-success));
}
.dl__state--bad {
  color: rgb(var(--v-theme-error));
}
.dl__facts > div {
  grid-template-columns: minmax(96px, 38%) minmax(0, 1fr);
}
.dl__facts dd {
  display: grid;
  justify-items: start;
}
.dl__rec {
  font-size: 0.75rem;
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
  text-align: start;
}
.dl__warn {
  display: grid;
  gap: 2px;
  margin: 0;
  padding-inline-start: 16px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-warning));
  text-align: start;
}
.dl__foot {
  display: flex;
  justify-content: flex-end;
}
</style>
