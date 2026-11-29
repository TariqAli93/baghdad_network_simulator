<script setup lang="ts">
/**
 * The project list on the screen's start side: the studio database's projects (one per study area with data,
 * created by the legacy import) and the configured study areas it does not hold yet (marked as pending), or the
 * configured study areas while no import has run.
 */
import { useI18n } from 'vue-i18n'

import Qty from '@/components/Qty.vue'
import type { ProjectRow } from '@/features/projects/util'
import { pendingNote, roleLabel } from '@/features/projects/util'
import { stamp } from '@/lib/format'

const props = defineProps<{ rows: ProjectRow[]; selected: string | null; active: string | null }>()
const emit = defineEmits<{ select: [key: string] }>()
const { t, te } = useI18n()

const role = (r: string | null) => roleLabel(r, t, te)

function onKey(e: KeyboardEvent, i: number): void {
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? props.rows.length - 1 : null
  if (next === null) return
  e.preventDefault()
  const r = props.rows[Math.max(0, Math.min(props.rows.length - 1, next))]
  if (!r) return
  emit('select', r.key)
  const list = (e.currentTarget as HTMLElement).parentElement
  ;(list?.children[props.rows.indexOf(r)] as HTMLElement | undefined)?.focus()
}
</script>

<template>
  <ul role="listbox" :aria-label="t('nav.projects')" class="tw:list-none tw:grid tw:gap-0.5 tw:p-1.5">
    <li
      v-for="(r, i) in rows"
      :key="r.key"
      role="option"
      :aria-selected="selected === r.key"
      :data-project="r.key"
      :tabindex="selected === r.key || (!selected && i === 0) ? 0 : -1"
      class="prj tw:cursor-pointer tw:rounded-control tw:px-2.5 tw:py-2"
      :class="{ 'prj--on': selected === r.key }"
      @click="emit('select', r.key)"
      @keydown.enter.prevent="emit('select', r.key)"
      @keydown.space.prevent="emit('select', r.key)"
      @keydown="onKey($event, i)"
    >
      <div class="tw:flex tw:min-w-0 tw:items-center tw:gap-2">
        <bdi dir="ltr" class="mono tw:min-w-0 tw:truncate tw:text-xs! tw:font-semibold tw:text-ink" :title="r.name">{{ r.name }}</bdi>
        <span v-if="active === r.key" class="prj__active tw:shrink-0 tw:rounded-sm tw:px-1 tw:text-2xs tw:font-medium">{{ t('projects.active') }}</span>
      </div>
      <div class="tw:mt-0.5 tw:flex tw:flex-wrap tw:items-center tw:gap-x-1.5 tw:text-2xs tw:text-ink-2">
        <span>{{ role(r.role) }}</span>
        <template v-if="r.approved !== null">
          <span aria-hidden="true" class="tw:text-ink-3">·</span>
          <span :class="r.approved ? 'tw:text-ok' : 'tw:text-ink-3'">{{ r.approved ? t('projects.approved') : t('projects.notApproved') }}</span>
        </template>
      </div>
      <div class="tw:mt-1 tw:flex tw:flex-wrap tw:gap-x-3 tw:gap-y-0.5 tw:text-2xs tw:text-ink-3">
        <Qty :value="r.km2?.toFixed(2)" unit="km²" />
        <span>{{ t('projects.experimentsCount', { n: r.experiments }) }}</span>
        <span>{{ t('projects.runsCount', { n: r.runs }) }}</span>
        <span v-if="r.variants !== null">{{ t('projects.variantsCount', { n: r.variants }) }}</span>
      </div>
      <div v-if="pendingNote(r)" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3" data-testid="project-pending" :data-origin="r.createdInStudio ? 'studio' : 'config'">{{ t(pendingNote(r)!) }}</div>
      <div v-if="r.lastActivity" class="tw:mt-0.5 tw:text-2xs tw:text-ink-3">
        {{ t('projects.lastActivity') }}: <bdi dir="ltr" class="num">{{ stamp(r.lastActivity) }}</bdi>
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
  background: rgba(var(--v-theme-primary), 0.08);
  border-color: rgba(var(--v-theme-primary), 0.35);
}
.prj__active {
  color: rgb(var(--v-theme-primary));
  border: 1px solid rgba(var(--v-theme-primary), 0.45);
}
</style>
