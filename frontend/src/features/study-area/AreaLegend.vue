<script setup lang="ts">
/**
 * Map legend of the Study Area (Atlas's legend sheet, issue 6): what the building colour means (height source with
 * the counts of each category, or height on the backend's sequential ramp, never mirrored) and the area outlines. It
 * folds into a pill naming what it shows; the page places it at the free map's start corner, never over a sheet.
 */
import { ChevronsDownUp, Layers } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { categoryLabel } from '@/features/projects/util'
import { CATEGORY_ORDER } from '@/features/study-area/report'

const props = defineProps<{
  fill: 'category' | 'height'
  categoryColors: Record<string, string>
  counts: Record<string, number> | undefined
  lut: string[]
  range: [number, number]
}>()
const open = defineModel<boolean>('open', { default: true })
const { t, te } = useI18n()

const categories = computed(() => {
  const present = Object.keys(props.counts ?? {})
  return [...CATEGORY_ORDER, ...present.filter((c) => !(CATEGORY_ORDER as readonly string[]).includes(c))].filter((c) => (props.counts?.[c] ?? 0) > 0)
})
const gradient = computed(() => {
  const lut = props.lut
  if (!lut.length) return 'transparent'
  const stops = Array.from({ length: 7 }, (_, i) => `${lut[Math.round(((lut.length - 1) * i) / 6)]} ${(i / 6) * 100}%`)
  return `linear-gradient(to right, ${stops.join(', ')})`
})
const ticks = computed(() => Array.from({ length: 4 }, (_, i) => Math.round(props.range[0] + ((props.range[1] - props.range[0]) * i) / 3)))
const title = computed(() => (props.fill === 'category' ? t('studyArea.legend.category') : t('studyArea.legend.height')))
const label = (c: string) => categoryLabel(c, t, te)
</script>

<template>
  <button v-if="!open" type="button" class="al-pill" :title="t('shell.sheet.reopen', { name: t('shell.legend.title') })" data-testid="area-legend-pill" @click="open = true">
    <Layers :size="16" aria-hidden="true" />
    <span class="al-pill__title">{{ title }}</span>
    <span v-if="fill === 'height'" class="al-pill__ramp" :style="{ background: gradient }" aria-hidden="true" />
    <span v-else class="al-pill__dots" aria-hidden="true"><span v-for="c in categories" :key="c" :style="{ background: categoryColors[c] ?? 'transparent' }" /></span>
  </button>
  <section v-else class="al" role="group" :aria-label="`${t('shell.legend.title')}: ${title}`" data-testid="area-legend">
    <header class="al__head">
      <span class="al__title">{{ title }}</span>
      <bdi v-if="fill === 'height'" dir="ltr" class="al__unit">m</bdi>
      <span class="al__fill" />
      <button type="button" class="at-icon at-icon--sm" :aria-label="t('shell.sheet.collapse', { name: t('shell.legend.title') })" :title="t('shell.sheet.collapse', { name: t('shell.legend.title') })" @click="open = false">
        <ChevronsDownUp :size="16" />
      </button>
    </header>
    <ul v-if="fill === 'category'" class="al__cats">
      <li v-for="c in categories" :key="c">
        <span class="al__sw" :style="{ background: categoryColors[c] ?? 'transparent' }" aria-hidden="true" />
        <span class="al__name">{{ label(c) }}</span>
        <bdi dir="ltr" class="al__n num">{{ (counts?.[c] ?? 0).toLocaleString('en') }}</bdi>
      </li>
    </ul>
    <div v-else dir="ltr" class="al__scale">
      <div class="al__bar" :style="{ background: gradient }" />
      <div class="al__ticks">
        <span v-for="(tick, i) in ticks" :key="i" class="num">{{ tick }}{{ i === ticks.length - 1 ? '+' : '' }}</span>
      </div>
    </div>
    <p v-if="fill === 'height'" class="at-note">{{ t('studyArea.legend.clamped', { max: range[1] }) }}</p>
    <div class="al__lines">
      <span><span class="al__line" aria-hidden="true" />{{ t('studyArea.legend.receiver') }}</span>
      <span><span class="al__line al__line--clip" aria-hidden="true" />{{ t('studyArea.legend.clip') }}</span>
    </div>
  </section>
</template>

<style scoped>
.al {
  display: grid;
  gap: 8px;
  inline-size: 248px;
  padding: 8px 12px 12px;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.al__head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-inline-end: -6px;
}
.al__title {
  font-size: 0.8125rem;
  font-weight: 600;
}
.al__unit {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.al__fill {
  flex: 1;
}
.al__cats {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 0.8125rem;
}
.al__cats li {
  display: flex;
  align-items: center;
  gap: 8px;
}
.al__sw {
  inline-size: 12px;
  block-size: 12px;
  border-radius: 3px;
  flex: none;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.2);
}
.al__name {
  flex: 1;
  color: rgb(var(--v-theme-ink-2));
}
.al__n {
  color: rgb(var(--v-theme-ink-3));
}
.al__bar {
  block-size: 10px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(var(--v-theme-ink), 0.15);
}
.al__ticks {
  display: flex;
  justify-content: space-between;
  margin-block-start: 4px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
}
.al__lines {
  display: grid;
  gap: 4px;
  padding-block-start: 8px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.al__lines > span {
  display: flex;
  align-items: center;
  gap: 8px;
}
.al__line {
  inline-size: 20px;
  flex: none;
  border-block-start: 1.5px dashed rgb(var(--v-theme-map-area));
}
.al__line--clip {
  opacity: 0.5;
  border-block-start-width: 1px;
}
.al-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  block-size: 40px;
  padding-inline: 12px 14px;
  border-radius: 999px;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.al-pill:hover {
  box-shadow: var(--bns-elev-2);
}
.al-pill__title {
  font-weight: 600;
}
.al-pill__ramp {
  inline-size: 48px;
  block-size: 8px;
  border-radius: 3px;
}
.al-pill__dots {
  display: inline-flex;
  gap: 3px;
}
.al-pill__dots > span {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
}
</style>
