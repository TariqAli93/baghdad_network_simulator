<script setup lang="ts">
/** The project list (prototype: one project per study area), on the screen's start side. */
import { useI18n } from 'vue-i18n'

import type { StudyAreaOut } from '@/api/generated/model'
import Qty from '@/components/Qty.vue'
import type { AreaCounts } from '@/features/projects/util'
import { keyOf, receiverKm2 } from '@/features/projects/util'

const props = defineProps<{ areas: StudyAreaOut[]; counts: Map<string, AreaCounts>; selected: string | null; active: string | null }>()
const emit = defineEmits<{ select: [name: string] }>()
const { t, te } = useI18n()

function role(r: string): string {
  const k = `projects.role.${keyOf(r)}`
  return te(k) ? t(k) : r
}

function onKey(e: KeyboardEvent, i: number): void {
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? props.areas.length - 1 : null
  if (next === null) return
  e.preventDefault()
  const a = props.areas[Math.max(0, Math.min(props.areas.length - 1, next))]
  if (!a) return
  emit('select', a.name)
  const list = (e.currentTarget as HTMLElement).parentElement
  ;(list?.children[props.areas.indexOf(a)] as HTMLElement | undefined)?.focus()
}
</script>

<template>
  <ul role="listbox" :aria-label="t('nav.projects')" class="tw:list-none tw:grid tw:gap-0.5 tw:p-1.5">
    <li
      v-for="(a, i) in areas"
      :key="a.name"
      role="option"
      :aria-selected="selected === a.name"
      :tabindex="selected === a.name || (!selected && i === 0) ? 0 : -1"
      class="prj tw:cursor-pointer tw:rounded-control tw:px-2.5 tw:py-2"
      :class="{ 'prj--on': selected === a.name }"
      @click="emit('select', a.name)"
      @keydown.enter.prevent="emit('select', a.name)"
      @keydown.space.prevent="emit('select', a.name)"
      @keydown="onKey($event, i)"
    >
      <div class="tw:flex tw:min-w-0 tw:items-center tw:gap-2">
        <bdi dir="ltr" class="mono tw:min-w-0 tw:truncate tw:text-xs! tw:font-semibold tw:text-ink" :title="a.name">{{ a.name }}</bdi>
        <span v-if="active === a.name" class="prj__active tw:shrink-0 tw:rounded-sm tw:px-1 tw:text-2xs tw:font-medium">{{ t('projects.active') }}</span>
      </div>
      <div class="tw:mt-0.5 tw:flex tw:flex-wrap tw:items-center tw:gap-x-1.5 tw:text-2xs tw:text-ink-2">
        <span>{{ role(a.role) }}</span>
        <span aria-hidden="true" class="tw:text-ink-3">·</span>
        <span :class="a.approved ? 'tw:text-ok' : 'tw:text-ink-3'">{{ a.approved ? t('projects.approved') : t('projects.notApproved') }}</span>
      </div>
      <div class="tw:mt-1 tw:flex tw:flex-wrap tw:gap-x-3 tw:gap-y-0.5 tw:text-2xs tw:text-ink-3">
        <Qty :value="receiverKm2(a)?.toFixed(2)" unit="km²" />
        <span>{{ t('projects.experimentsCount', { n: counts.get(a.name)?.experiments ?? 0 }) }}</span>
        <span>{{ t('projects.runsCount', { n: counts.get(a.name)?.runs ?? 0 }) }}</span>
        <span>{{ t('projects.variantsCount', { n: a.variants.length }) }}</span>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.prj {
  border: 1px solid transparent;
}
.prj:hover {
  background: rgb(var(--v-theme-surface-variant));
}
.prj--on,
.prj--on:hover {
  background: rgb(var(--v-theme-primary) / 0.08);
  border-color: rgb(var(--v-theme-primary) / 0.35);
}
.prj__active {
  color: rgb(var(--v-theme-primary));
  border: 1px solid rgb(var(--v-theme-primary) / 0.45);
}
</style>
