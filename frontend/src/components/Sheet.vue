<script setup lang="ts">
/**
 * Atlas's floating sheet: a level-1 (or level-2) surface with a head (icon, title, meta, actions), an optional
 * toolbar, a scrolling body and a foot. The parent places it on the map or the page (an absolutely positioned anchor,
 * 12 px off the edges); the sheet sizes itself along its resize edge.
 *
 * - Folded, it becomes a pill that names what it holds ("Stations · 4 of 4 on") and reopens it.
 * - Resizable along one edge: pointer drag, or the arrow keys on the grip (towards the edge grows; Shift for 48 px
 *   steps; Home / End for the limits; Enter folds); double-click folds.
 * - `persist` keeps size and fold state in this browser under that id (components/sheets.ts); v-model:size and
 *   v-model:collapsed work with or without it.
 */
import { ChevronsDownUp, X } from '@lucide/vue'
import { computed, ref, type Component } from 'vue'
import { useI18n } from 'vue-i18n'

import { clampSize, keyDelta, resizeDelta, useSheetState, type SheetEdge } from './sheets'

const props = withDefaults(
  defineProps<{
    title: string
    icon?: Component | null
    /** the pill's second part: what the sheet holds right now */
    meta?: string | null
    resize?: SheetEdge | null
    size?: number
    collapsed?: boolean
    defaultSize?: number
    min?: number
    max?: number
    /** keep size and fold state in this browser under this id */
    persist?: string | null
    /** the head's close action replaces folding (a contextual card) */
    closable?: boolean
    /** the sheet cannot fold (always shown) */
    fixed?: boolean
    elevation?: 1 | 2
    testid?: string
  }>(),
  { icon: null, meta: null, resize: null, size: undefined, collapsed: undefined, defaultSize: 360, min: 160, max: 1200, persist: null, closable: false, fixed: false, elevation: 1, testid: undefined },
)
const emit = defineEmits<{ 'update:size': [value: number]; 'update:collapsed': [value: boolean]; close: [] }>()
const { t } = useI18n()
const dragging = ref(false)

const kept = props.persist ? useSheetState(props.persist, { size: props.defaultSize, collapsed: false }) : null
const localSize = ref(props.defaultSize)
const localCollapsed = ref(false)

const current = computed(() => clampSize(props.size ?? kept?.size ?? localSize.value, props.min, props.max))
const folded = computed(() => !props.fixed && (props.collapsed ?? kept?.collapsed ?? localCollapsed.value))

function setSize(v: number): void {
  const s = clampSize(v, props.min, props.max)
  localSize.value = s
  if (kept) kept.size = s
  emit('update:size', s)
}
function setFolded(v: boolean): void {
  localCollapsed.value = v
  if (kept) kept.collapsed = v
  emit('update:collapsed', v)
}

const style = computed(() => {
  if (!props.resize || folded.value) return undefined
  return props.resize.startsWith('inline') ? { inlineSize: `${current.value}px` } : { blockSize: `${current.value}px` }
})

function isRtl(el: HTMLElement): boolean {
  return getComputedStyle(el).direction === 'rtl'
}

function startDrag(e: PointerEvent): void {
  if (!props.resize) return
  const el = e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  dragging.value = true
  const rtl = isRtl(el)
  const [x0, y0] = [e.clientX, e.clientY]
  const initial = current.value
  const edge = props.resize
  const move = (ev: PointerEvent) => setSize(initial + resizeDelta(edge, rtl, ev.clientX - x0, ev.clientY - y0))
  const up = () => {
    dragging.value = false
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}

function onKey(e: KeyboardEvent): void {
  if (!props.resize) return
  const d = keyDelta(props.resize, isRtl(e.currentTarget as HTMLElement), e.key, e.shiftKey)
  if (d !== null) setSize(current.value + d)
  else if (e.key === 'Home') setSize(props.min)
  else if (e.key === 'End') setSize(props.max)
  else if (e.key === 'Enter' && !props.fixed) setFolded(true)
  else return
  e.preventDefault()
}
</script>

<template>
  <button
    v-if="folded"
    type="button"
    class="pill"
    :aria-label="`${title}${meta ? ` · ${meta}` : ''}`"
    :title="t('shell.sheet.reopen', { name: title })"
    :data-testid="testid ? `${testid}-pill` : undefined"
    @click="setFolded(false)"
  >
    <component :is="icon" v-if="icon" :size="16" class="pill__icon" aria-hidden="true" />
    <span class="pill__title">{{ title }}</span>
    <span v-if="meta" class="pill__meta">{{ meta }}</span>
  </button>
  <section v-else class="sheet" :class="[`sheet--e${elevation}`, { 'sheet--dragging': dragging }]" :style="style" :aria-label="title" :data-testid="testid">
    <header class="sheet__head">
      <component :is="icon" v-if="icon" :size="17" class="sheet__icon" aria-hidden="true" />
      <h2 class="sheet__title">{{ title }}</h2>
      <div class="sheet__meta"><slot name="meta">{{ meta }}</slot></div>
      <div class="sheet__actions">
        <slot name="actions" />
        <button v-if="closable" type="button" class="at-icon at-icon--sm" :aria-label="t('common.close')" :title="t('common.close')" @click="emit('close')"><X :size="16" /></button>
        <button
          v-else-if="!fixed"
          type="button"
          class="at-icon at-icon--sm"
          :aria-label="t('shell.sheet.collapse', { name: title })"
          :title="t('shell.sheet.collapse', { name: title })"
          :data-testid="testid ? `${testid}-collapse` : undefined"
          @click="setFolded(true)"
        >
          <ChevronsDownUp :size="16" />
        </button>
      </div>
    </header>
    <div v-if="$slots.toolbar" class="sheet__toolbar"><slot name="toolbar" /></div>
    <div class="sheet__body"><slot /></div>
    <div v-if="$slots.footer" class="sheet__foot"><slot name="footer" /></div>
    <div
      v-if="resize"
      class="sheet__grip"
      :class="`sheet__grip--${resize}`"
      role="separator"
      :aria-orientation="resize.startsWith('block') ? 'horizontal' : 'vertical'"
      :aria-label="t('shell.sheet.resize', { name: title })"
      :aria-valuenow="current"
      :aria-valuemin="min"
      :aria-valuemax="max"
      tabindex="0"
      @pointerdown="startDrag"
      @keydown="onKey"
      @dblclick="!fixed && setFolded(true)"
    />
  </section>
</template>

<style scoped>
.sheet {
  position: relative;
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  max-block-size: 100%;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
}
.sheet--e2 {
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--bns-elev-2);
}
.sheet--dragging {
  user-select: none;
}
.sheet__head {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
  min-block-size: 48px;
  padding-block: 6px;
  padding-inline: 16px 8px;
}
.sheet__icon {
  flex: none;
  color: rgb(var(--v-theme-ink-2));
}
.sheet__title {
  font-size: 1rem;
  line-height: 1.3;
  font-weight: 600;
  white-space: nowrap;
}
.sheet__meta {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  overflow: hidden;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
  white-space: nowrap;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}
.sheet__actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
}
.sheet__toolbar {
  flex: none;
  padding-inline: 16px;
  padding-block-end: 10px;
}
.sheet__body {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
  overscroll-behavior: contain;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sheet__foot {
  flex: none;
  padding: 10px 16px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  border-end-start-radius: 12px;
  border-end-end-radius: 12px;
  background: rgb(var(--v-theme-surface-variant));
}
.sheet__grip {
  position: absolute;
  z-index: 2;
  touch-action: none;
}
.sheet__grip--inline-end,
.sheet__grip--inline-start {
  inset-block: 12px;
  inline-size: 8px;
  cursor: col-resize;
}
.sheet__grip--inline-end {
  inset-inline-end: -4px;
}
.sheet__grip--inline-start {
  inset-inline-start: -4px;
}
.sheet__grip--block-start,
.sheet__grip--block-end {
  inset-inline: 12px;
  block-size: 8px;
  cursor: row-resize;
}
.sheet__grip--block-start {
  inset-block-start: -4px;
}
.sheet__grip--block-end {
  inset-block-end: -4px;
}
.sheet__grip::after {
  content: '';
  position: absolute;
  border-radius: 2px;
  background: rgba(var(--v-theme-ink), 0);
  transition: background-color 120ms ease-out;
}
.sheet__grip--inline-end::after,
.sheet__grip--inline-start::after {
  inset-block: 40%;
  inset-inline-start: 2px;
  inline-size: 4px;
}
.sheet__grip--block-start::after,
.sheet__grip--block-end::after {
  inset-inline: 44%;
  inset-block-start: 2px;
  block-size: 4px;
}
.sheet__grip:hover::after,
.sheet__grip:focus-visible::after,
.sheet--dragging .sheet__grip::after {
  background: rgba(var(--v-theme-ink), 0.35);
}
.sheet__grip:focus-visible {
  outline-offset: 0;
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-inline-size: 100%;
  block-size: 40px;
  padding-inline: 12px 14px;
  border-radius: 999px;
  font-size: 0.875rem;
  white-space: nowrap;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  transition: box-shadow 150ms ease-out;
}
.pill:hover {
  box-shadow: var(--bns-elev-2);
}
.pill:active {
  scale: 0.97;
}
.pill__icon {
  flex: none;
  color: rgb(var(--v-theme-ink-2));
}
.pill__title {
  font-weight: 600;
}
.pill__meta {
  min-inline-size: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: rgb(var(--v-theme-ink-2));
  font-variant-numeric: tabular-nums;
}
@media (prefers-reduced-motion: reduce) {
  .pill:active {
    scale: none;
  }
}
</style>
