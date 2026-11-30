<script setup lang="ts">
/**
 * Drawing an outline with the keyboard (issue 12): while it is on, the map (focused with Tab, moved with the arrow keys,
 * zoomed with + and −) takes Enter to place a point at its centre cross and Backspace to remove the last one; the same
 * actions are buttons here. A rectangle is two opposite corners, a circle its centre and the radius typed here, a
 * polygon three or more points and "Finish". The finished outline is measured like one drawn with the pointer
 * (keyboardDraw.ts). The page owns the map: it places the points and adds the outline (events up).
 */
import { Check, Crosshair, Keyboard, Undo2, X } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import Segmented from '@/components/Segmented.vue'
import Toggle from '@/components/Toggle.vue'
import { kbdOutline } from '@/features/study-area/keyboardDraw'
import LiveField from '@/features/study-area/LiveField.vue'
import { useStudyAreaStore } from '@/features/study-area/store'

const emit = defineEmits<{ place: []; finish: [] }>()
const { t } = useI18n()
const store = useStudyAreaStore()
const k = computed(() => store.kbd)

const kinds = computed(() => (['polygon', 'rectangle', 'circle'] as const).map((v) => ({ value: v, label: t(`studyArea.draw.kinds.${v}`) })))
const last = computed(() => k.value.points[k.value.points.length - 1] ?? null)
/** why "Finish" cannot add the outline yet (the next thing to place) */
const missing = computed(() => {
  const out = kbdOutline(k.value.kind, k.value.points, k.value.radius_m ?? Number.NaN)
  return out.ok ? null : t(`studyArea.kbd.${out.reason}`)
})
function setKind(v: 'polygon' | 'rectangle' | 'circle'): void {
  store.kbd.kind = v
  store.kbd.points = []
  store.kbd.note = null
}
function removeLast(): void {
  store.kbd.points = store.kbd.points.slice(0, -1)
  store.kbd.note = null
}
function cancel(): void {
  store.kbd.points = []
  store.kbd.note = null
}
</script>

<template>
  <section class="kd" aria-labelledby="kd-title" data-testid="keyboard-draw">
    <div class="kd__head">
      <Keyboard :size="16" aria-hidden="true" />
      <h3 id="kd-title" class="kd__title">{{ t('studyArea.kbd.title') }}</h3>
      <Toggle v-model="store.kbd.on" :label="t('studyArea.kbd.title')" testid="kbd-on" />
    </div>
    <p class="at-note">{{ t('studyArea.kbd.help') }}</p>
    <template v-if="k.on">
      <Segmented :model-value="k.kind" :options="kinds" :label="t('studyArea.kbd.kind')" size="sm" block testid="kbd-kind" @update:model-value="setKind" />
      <LiveField v-if="k.kind === 'circle'" v-model="store.kbd.radius_m" :label="t('studyArea.draw.radius')" unit="m" testid="kbd-radius" />
      <p class="at-note">{{ t(`studyArea.kbd.steps.${k.kind}`) }}</p>
      <div class="kd__state">
        <span class="kd__count num">{{ t('studyArea.kbd.points', { n: k.points.length }) }}</span>
        <bdi v-if="last" dir="ltr" class="kd__last num">{{ last[1].toFixed(5) }}°N {{ last[0].toFixed(5) }}°E</bdi>
      </div>
      <div class="kd__btns">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="kbd-place" @click="emit('place')">
          <Crosshair :size="15" aria-hidden="true" />{{ k.kind === 'circle' ? t('studyArea.kbd.placeCircle') : t('studyArea.kbd.place') }}
        </button>
        <button v-if="k.kind === 'polygon'" type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="!!missing" :title="missing ?? undefined" data-testid="kbd-finish" @click="emit('finish')">
          <Check :size="15" aria-hidden="true" />{{ t('studyArea.kbd.finish') }}
        </button>
        <button type="button" class="at-icon at-icon--sm" :disabled="!k.points.length" :aria-label="t('studyArea.kbd.removeLast')" :title="t('studyArea.kbd.removeLast')" data-testid="kbd-undo" @click="removeLast">
          <Undo2 :size="16" />
        </button>
        <button type="button" class="at-icon at-icon--sm" :disabled="!k.points.length" :aria-label="t('common.cancel')" :title="t('common.cancel')" @click="cancel">
          <X :size="16" />
        </button>
      </div>
      <p v-if="k.kind === 'polygon' && missing" class="at-note">{{ missing }}</p>
    </template>
    <p class="kd__live" :class="{ 'kd__live--bad': k.note?.bad }" role="status" aria-live="polite" data-testid="kbd-note">{{ k.note?.text ?? '' }}</p>
  </section>
</template>

<style scoped>
.kd {
  display: grid;
  gap: 10px;
  padding: 16px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.kd__head {
  display: flex;
  align-items: center;
  gap: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.kd__title {
  flex: 1;
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.kd__state {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
  font-size: 0.8125rem;
}
.kd__count {
  font-weight: 600;
}
.kd__last {
  color: rgb(var(--v-theme-ink-3));
}
.kd__btns {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.kd__live {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.kd__live--bad {
  color: rgb(var(--v-theme-error));
}
</style>
