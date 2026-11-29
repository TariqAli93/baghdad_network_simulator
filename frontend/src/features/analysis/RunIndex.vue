<script setup lang="ts">
/**
 * The index of a Comparison page (Folio's index sheet): the saved runs to choose from, newest first, each with its
 * time, recorded classification, profile and backend, carriers and stations, and dataset variant. `one`: a listbox
 * (arrow keys, Home / End) choosing the run shown. `many`: checkboxes in the order chosen — the first chosen run is the
 * reference of the comparability check. A filter narrows the list by time, variant, profile or identifier.
 */
import { Search } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RunListItem } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import { stamp } from '@/lib/format'

const props = defineProps<{ runs: RunListItem[]; mode: 'one' | 'many'; selected: string[]; title: string; testid?: string }>()
const emit = defineEmits<{ choose: [id: string]; toggle: [id: string, on: boolean] }>()
const { t } = useI18n()

const filter = ref('')
const shown = computed(() => {
  const q = filter.value.trim().toLowerCase()
  if (!q) return props.runs
  return props.runs.filter((r) => [stamp(r.created_utc), r.run_id, r.variant ?? '', r.profile ?? '', r.kind].some((s) => s.toLowerCase().includes(q)))
})
const order = (id: string) => props.selected.indexOf(id)

function onKey(e: KeyboardEvent, i: number): void {
  const list = shown.value
  const next = e.key === 'ArrowDown' ? i + 1 : e.key === 'ArrowUp' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? list.length - 1 : null
  if (next === null || next < 0 || next >= list.length) return
  e.preventDefault()
  emit('choose', list[next]!.run_id)
  ;((e.currentTarget as HTMLElement).parentElement?.children[next] as HTMLElement | undefined)?.focus()
}
const kindText = (k: string) => (['multi_site', 'site_plan', 'single_site'].includes(k) ? t(`analysis.index.kind.${k}`) : k)
</script>

<template>
  <nav class="ri" :aria-label="title" :data-testid="testid">
    <header class="ri__head">
      <h2 class="ri__title">{{ title }}</h2>
      <span class="ri__count num">{{ runs.length }}</span>
    </header>
    <label class="ri__filter">
      <Search :size="15" aria-hidden="true" class="ri__filter-icon" />
      <!-- :value + @input, not v-model: a native text v-model would add an export to the shared vue chunk -->
      <input :value="filter" type="search" class="ri__input" :placeholder="t('analysis.index.filter')" :aria-label="t('analysis.index.filter')" autocomplete="off" spellcheck="false" @input="filter = ($event.target as HTMLInputElement).value" />
    </label>
    <p v-if="mode === 'many'" class="ri__note">{{ t('analysis.index.manyNote') }}</p>
    <p v-if="!shown.length" class="ri__empty">{{ t('analysis.index.none') }}</p>

    <ul v-else-if="mode === 'one'" role="listbox" class="ri__list" :aria-label="title">
      <li
        v-for="(r, i) in shown"
        :key="r.run_id"
        role="option"
        class="ri__row"
        :aria-selected="selected.includes(r.run_id)"
        :tabindex="selected.includes(r.run_id) || (!shown.some((x) => selected.includes(x.run_id)) && i === 0) ? 0 : -1"
        :title="r.run_id"
        :data-run="r.run_id"
        @click="emit('choose', r.run_id)"
        @keydown.enter.prevent="emit('choose', r.run_id)"
        @keydown.space.prevent="emit('choose', r.run_id)"
        @keydown="onKey($event, i)"
      >
        <span class="ri__top">
          <bdi dir="ltr" class="ri__date num">{{ stamp(r.created_utc) }}</bdi>
          <ClassificationBadge :result="r.classification.result" :label="r.recorded_label || r.classification.label" compact />
        </span>
        <span class="ri__meta">
          <bdi dir="ltr">{{ r.profile ?? '—' }} · {{ r.backend }}</bdi>
          <span>{{ t('analysis.carriersN', { n: r.carriers.length }) }}</span>
          <span>{{ t('analysis.stationsN', { n: r.stations }) }}</span>
        </span>
        <bdi dir="ltr" class="ri__variant">{{ r.variant ?? '—' }}</bdi>
      </li>
    </ul>

    <ul v-else class="ri__list">
      <li v-for="r in shown" :key="r.run_id">
        <label class="ri__row ri__row--check" :class="{ 'ri__row--on': order(r.run_id) >= 0 }" :title="r.run_id" :data-run="r.run_id">
          <input type="checkbox" class="ri__check" :checked="order(r.run_id) >= 0" @change="emit('toggle', r.run_id, ($event.target as HTMLInputElement).checked)" />
          <span class="ri__body">
            <span class="ri__top">
              <bdi dir="ltr" class="ri__date num">{{ stamp(r.created_utc) }}</bdi>
              <span v-if="order(r.run_id) === 0" class="at-tag">{{ t('analysis.runs.reference') }}</span>
              <span v-else-if="order(r.run_id) > 0" class="ri__ord num">{{ order(r.run_id) + 1 }}</span>
            </span>
            <span class="ri__meta">
              <span>{{ kindText(r.kind) }}</span>
              <bdi dir="ltr">{{ r.profile ?? '—' }} · {{ r.backend }}</bdi>
              <ClassificationBadge :result="r.classification.result" :label="r.recorded_label || r.classification.label" compact />
            </span>
            <bdi dir="ltr" class="ri__variant">{{ r.variant ?? '—' }}</bdi>
          </span>
        </label>
      </li>
    </ul>
  </nav>
</template>

<style scoped>
.ri {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-block-size: 0;
  padding: 14px 10px 16px;
}
.ri__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding-inline: 6px;
}
.ri__title {
  font-size: 0.9375rem;
  font-weight: 600;
}
.ri__count {
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ri__filter {
  display: flex;
  align-items: center;
  gap: 6px;
  block-size: 32px;
  margin-inline: 4px;
  padding-inline: 8px;
  border-radius: 8px;
  background: rgb(var(--v-theme-surface-sunken));
  border: 1px solid rgb(var(--v-theme-field-border));
}
.ri__filter:focus-within {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
}
.ri__filter-icon {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
}
.ri__input {
  flex: 1;
  min-inline-size: 0;
  border: 0;
  outline: none;
  background: transparent;
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.8125rem;
}
.ri__input:focus-visible {
  outline: none;
}
.ri__input::placeholder {
  color: rgb(var(--v-theme-ink-3));
}
.ri__note,
.ri__empty {
  padding-inline: 6px;
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
}
.ri__list {
  display: grid;
  gap: 2px;
}
.ri__row {
  display: grid;
  gap: 2px;
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 120ms ease-out;
}
.ri__row:hover {
  background: rgba(var(--v-theme-ink), 0.06);
}
.ri__row[aria-selected='true'],
.ri__row--on {
  background: rgb(var(--v-theme-selected-bg));
  box-shadow: inset 3px 0 0 rgb(var(--v-theme-ink));
}
:global([dir='rtl']) .ri__row[aria-selected='true'],
:global([dir='rtl']) .ri__row--on {
  box-shadow: inset -3px 0 0 rgb(var(--v-theme-ink));
}
.ri__row:focus-visible {
  outline-offset: -2px;
}
.ri__row--check {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}
.ri__check {
  flex: none;
  inline-size: 15px;
  block-size: 15px;
  margin-block-start: 3px;
  accent-color: rgb(var(--v-theme-ink));
}
.ri__body {
  display: grid;
  flex: 1;
  gap: 2px;
  min-inline-size: 0;
}
.ri__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.ri__date {
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.ri__ord {
  display: grid;
  place-items: center;
  min-inline-size: 20px;
  block-size: 20px;
  border-radius: 999px;
  font-size: 0.6875rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border-strong));
}
.ri__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 10px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ri__variant {
  overflow: hidden;
  font-size: 0.75rem;
  white-space: nowrap;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-2));
}
</style>
