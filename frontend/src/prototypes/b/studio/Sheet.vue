<script setup lang="ts">
/**
 * A floating sheet anchored to an edge of the map (Atlas): level-1 surface, a header with the sheet's title and
 * actions, a scrolling body. Collapsed, it becomes a pill on the map that names what it holds and reopens it.
 * Resizable along one edge (pointer drag, or the arrow keys on the handle; Shift for larger steps; Enter collapses).
 * The parent places it (style) and keeps its size and state (useAtlasLayout).
 */
import { ChevronsDownUp, X } from '@lucide/vue'
import { ref, type Component } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{
    title: string
    icon?: Component | null
    /** the pill's second line: what the sheet holds right now */
    meta?: string | null
    resize?: 'inline-end' | 'block-start' | null
    size?: number
    min?: number
    max?: number
    /** the header's own close action replaces collapse (a contextual card) */
    closable?: boolean
    testid?: string
    elevation?: 1 | 2
  }>(),
  { icon: null, meta: null, resize: null, size: 0, min: 0, max: 9999, closable: false, testid: undefined, elevation: 1 },
)
const collapsed = defineModel<boolean>('collapsed', { default: false })
const emit = defineEmits<{ 'update:size': [value: number]; close: [] }>()
const { t } = useI18n()
const dragging = ref(false)

function clamp(v: number): number {
  return Math.round(Math.min(props.max, Math.max(props.min, v)))
}

function startDrag(e: PointerEvent): void {
  const el = e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  dragging.value = true
  const rtl = getComputedStyle(el).direction === 'rtl'
  const origin = props.resize === 'block-start' ? e.clientY : e.clientX
  const initial = props.size
  const move = (ev: PointerEvent) => {
    const delta = (props.resize === 'block-start' ? ev.clientY : ev.clientX) - origin
    const sign = props.resize === 'block-start' ? -1 : rtl ? -1 : 1
    emit('update:size', clamp(initial + sign * delta))
  }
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
  const rtl = getComputedStyle(e.currentTarget as HTMLElement).direction === 'rtl'
  const step = e.shiftKey ? 48 : 16
  const grow = props.resize === 'block-start' ? ['ArrowUp'] : [rtl ? 'ArrowLeft' : 'ArrowRight']
  const shrink = props.resize === 'block-start' ? ['ArrowDown'] : [rtl ? 'ArrowRight' : 'ArrowLeft']
  if (grow.includes(e.key)) emit('update:size', clamp(props.size + step))
  else if (shrink.includes(e.key)) emit('update:size', clamp(props.size - step))
  else if (e.key === 'Enter') collapsed.value = true
  else return
  e.preventDefault()
}
</script>

<template>
  <button
    v-if="collapsed"
    type="button"
    class="pill"
    :aria-label="`${title}${meta ? ` · ${meta}` : ''}`"
    :title="t('protoB.sheet.reopen', { name: title })"
    :data-testid="testid ? `${testid}-pill` : undefined"
    @click="collapsed = false"
  >
    <component :is="icon" v-if="icon" :size="16" class="pill__icon" aria-hidden="true" />
    <span class="pill__title">{{ title }}</span>
    <span v-if="meta" class="pill__meta">{{ meta }}</span>
  </button>
  <section v-else class="sheet" :class="[`sheet--e${elevation}`, { 'sheet--dragging': dragging }]" :aria-label="title" :data-testid="testid">
    <header class="sheet__head">
      <component :is="icon" v-if="icon" :size="17" class="sheet__icon" aria-hidden="true" />
      <h2 class="sheet__title">{{ title }}</h2>
      <div class="sheet__meta"><slot name="meta" /></div>
      <div class="sheet__actions">
        <slot name="actions" />
        <button v-if="closable" type="button" class="sheet__btn" :aria-label="t('common.close')" :title="t('common.close')" @click="emit('close')"><X :size="16" /></button>
        <button v-else type="button" class="sheet__btn" :aria-label="t('protoB.sheet.collapse', { name: title })" :title="t('protoB.sheet.collapse', { name: title })" :data-testid="testid ? `${testid}-collapse` : undefined" @click="collapsed = true">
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
      :aria-orientation="resize === 'block-start' ? 'horizontal' : 'vertical'"
      :aria-label="t('protoB.sheet.resize', { name: title })"
      :aria-valuenow="size"
      :aria-valuemin="min"
      :aria-valuemax="max"
      tabindex="0"
      @pointerdown="startDrag"
      @keydown="onKey"
      @dblclick="collapsed = true"
    />
  </section>
</template>

<style scoped>
.sheet {
  position: relative;
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  border-radius: 12px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
  color: rgb(var(--v-theme-ink));
  overflow: hidden;
}
.sheet--e2 {
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: var(--b-elev-2);
}
.sheet--dragging {
  user-select: none;
}
.sheet__head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-block-size: 48px;
  padding-block: 6px;
  padding-inline: 16px 8px;
  flex: none;
}
.sheet__icon {
  flex: none;
  color: rgb(var(--v-theme-ink-2));
}
.sheet__title {
  font-size: 16px;
  line-height: 1.3;
  font-weight: 600;
  white-space: nowrap;
}
.sheet__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  flex: 1;
  font-size: 13px;
  color: rgb(var(--v-theme-ink-3));
  overflow: hidden;
}
.sheet__actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex: none;
}
.sheet__btn {
  display: grid;
  place-items: center;
  inline-size: 32px;
  block-size: 32px;
  border-radius: 8px;
  color: rgb(var(--v-theme-ink-2));
}
.sheet__btn:hover {
  background: rgba(var(--v-theme-ink), 0.06);
  color: rgb(var(--v-theme-ink));
}
.sheet__btn:focus-visible,
.pill:focus-visible,
.sheet__grip:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 1px;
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
  border-block-start: 1px solid rgb(var(--v-theme-border));
  padding: 10px 16px;
  background: rgb(var(--v-theme-surface-variant));
}
.sheet__grip {
  position: absolute;
  z-index: 2;
  touch-action: none;
}
.sheet__grip--inline-end {
  inset-block: 12px;
  inset-inline-end: -3px;
  inline-size: 8px;
  cursor: col-resize;
}
.sheet__grip--block-start {
  inset-inline: 12px;
  inset-block-start: -3px;
  block-size: 8px;
  cursor: row-resize;
}
.sheet__grip::after {
  content: '';
  position: absolute;
  border-radius: 2px;
  background: rgba(var(--v-theme-ink), 0);
  transition: background-color 120ms ease-out;
}
.sheet__grip--inline-end::after {
  inset-block: 40% 40%;
  inset-inline-start: 2px;
  inline-size: 4px;
}
.sheet__grip--block-start::after {
  inset-inline: 44% 44%;
  inset-block-start: 2px;
  block-size: 4px;
}
.sheet__grip:hover::after,
.sheet__grip:focus-visible::after,
.sheet--dragging .sheet__grip::after {
  background: rgba(var(--v-theme-ink), 0.35);
}
.pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-inline-size: 100%;
  block-size: 40px;
  padding-inline: 12px 14px;
  border-radius: 999px;
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--b-elev-1);
  color: rgb(var(--v-theme-ink));
  font-size: 14px;
  white-space: nowrap;
  transition: box-shadow 150ms ease-out;
}
.pill:hover {
  box-shadow: var(--b-elev-2);
}
.pill:active {
  scale: 0.96;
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
