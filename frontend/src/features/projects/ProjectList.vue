<script setup lang="ts">
/**
 * The project register in the Projects page's index: the studio database's projects (one per study area with data)
 * and the configured study areas it does not hold yet (pending, with the reason that fits their origin), or the
 * configured study areas while no import has run. A listbox with one tab stop: arrows, Home and End move and choose.
 */
import { useI18n } from 'vue-i18n'

import type { ProjectRow } from '@/features/projects/util'
import { pendingNote, roleLabel } from '@/features/projects/util'
import { stamp } from '@/lib/format'
import { counted } from '@/lib/plural'

const props = defineProps<{ rows: ProjectRow[]; selected: string | null; active: string | null }>()
const emit = defineEmits<{ select: [key: string] }>()
const { t, te, locale } = useI18n()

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
  <ul role="listbox" :aria-label="t('nav.projects')" class="reg">
    <li
      v-for="(r, i) in rows"
      :key="r.key"
      role="option"
      :aria-selected="selected === r.key"
      :data-project="r.key"
      :tabindex="selected === r.key || (!selected && i === 0) ? 0 : -1"
      class="reg__row"
      @click="emit('select', r.key)"
      @keydown.enter.prevent="emit('select', r.key)"
      @keydown.space.prevent="emit('select', r.key)"
      @keydown="onKey($event, i)"
    >
      <div class="reg__line">
        <bdi dir="auto" class="reg__name" :title="r.name">{{ r.name }}</bdi>
        <span v-if="active === r.key" class="at-tag reg__active">{{ t('projects.isOpen') }}</span>
      </div>
      <div class="reg__meta">
        <span v-if="r.status" :data-status="r.status">{{ t(`projects.statusLabel.${r.status}`) }}</span>
        <span v-else>{{ role(r.role) }}</span>
        <template v-if="r.approved !== null">
          <span aria-hidden="true">·</span>
          <span :class="{ 'reg__ok': r.approved }">{{ r.approved ? t('projects.approved') : t('projects.notApproved') }}</span>
        </template>
        <span v-if="pendingNote(r)" class="at-tag at-tag--warn reg__pending" :title="t(pendingNote(r)!)" data-testid="project-pending" :data-origin="r.createdInStudio ? 'studio' : 'config'">{{ t('projects.pendingTag') }}</span>
      </div>
      <div class="reg__counts">
        <span v-if="r.km2 !== null"><bdi dir="ltr" class="num">{{ r.km2.toFixed(2) }} km²</bdi></span>
        <span>{{ counted(t, locale, 'data.counts.experiments', r.experiments) }}</span>
        <span>{{ counted(t, locale, 'data.counts.runs', r.runs) }}</span>
      </div>
      <!-- why it is not a database project yet: in full for the chosen row, as the tag's title for the others -->
      <p v-if="pendingNote(r) && selected === r.key" class="reg__note">{{ t(pendingNote(r)!) }}</p>
      <p v-if="r.lastActivity" class="reg__note">
        {{ t('projects.lastActivity') }} <bdi dir="ltr" class="num">{{ stamp(r.lastActivity) }}</bdi>
      </p>
    </li>
  </ul>
</template>

<style scoped>
.reg {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0 8px 8px;
  list-style: none;
}
.reg__row {
  display: grid;
  gap: 3px;
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 120ms ease-out;
}
.reg__row:hover {
  background: rgba(var(--v-theme-ink), 0.05);
}
.reg__row[aria-selected='true'] {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 3px 0 0 rgb(var(--v-theme-ink));
}
[dir='rtl'] .reg__row[aria-selected='true'] {
  box-shadow: inset -3px 0 0 rgb(var(--v-theme-ink));
}
.reg__row:focus-visible {
  outline-offset: -2px;
}
.reg__line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
}
.reg__name {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.reg__active {
  margin-inline-start: auto;
}
.reg__meta,
.reg__counts {
  display: flex;
  flex-wrap: wrap;
  column-gap: 6px;
  font-size: 0.75rem;
  line-height: 1.45;
}
.reg__meta {
  color: rgb(var(--v-theme-ink-2));
}
.reg__ok {
  color: rgb(var(--v-theme-success));
}
.reg__pending {
  margin-inline-start: 4px;
}
.reg__counts {
  column-gap: 10px;
  color: rgb(var(--v-theme-ink-3));
}
.reg__note {
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
html[lang='ar'] .reg__meta,
html[lang='ar'] .reg__counts,
html[lang='ar'] .reg__note {
  line-height: 1.6;
}
</style>
