<script setup lang="ts">
/**
 * The docked workspace of Direction A: the map in the centre, the network (start edge), the inspector (end edge) and
 * the results bay (below the map) docked to it, never over it. Splitters drag with the pointer or move with the arrow
 * keys (Shift: larger steps; Enter or a double click folds the pane). A folded pane becomes a labelled edge strip that
 * keeps a live summary and reopens the pane. Sizes and folds persist in the studio's interface store (its own screen
 * key, so the production Studio's layout is untouched). "Start" and "end" follow the reading direction.
 */
import { PanelBottomOpen, PanelLeftOpen, PanelRightOpen } from '@lucide/vue'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useUiStore } from '@/stores/ui'

import { metrics } from '../tokens'

export type Pane = 'left' | 'right' | 'bottom'
const SCREEN = 'proto-a'

defineProps<{ labels: Record<Pane, string> }>()
const ui = useUiStore()
const { t } = useI18n()
const sizes = { left: metrics.panels.left, right: metrics.panels.right, bottom: metrics.panels.bottom }
const left = computed(() => ui.panel(SCREEN, 'left', sizes))
const right = computed(() => ui.panel(SCREEN, 'right', sizes))
const bottom = computed(() => ui.panel(SCREEN, 'bottom', sizes))
const dragging = ref<Pane | null>(null)
const EDGE = metrics.rows.edge

const rtl = () => document.documentElement.dir === 'rtl'

function startDrag(id: Pane, e: PointerEvent): void {
  if (e.button !== 0) return
  const el = e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  dragging.value = id
  const origin = id === 'bottom' ? e.clientY : e.clientX
  const initial = ui.panel(SCREEN, id).size
  const move = (ev: PointerEvent) => {
    const delta = (id === 'bottom' ? ev.clientY : ev.clientX) - origin
    const sign = id === 'bottom' ? -1 : (id === 'left') !== rtl() ? 1 : -1
    ui.setPanelSize(SCREEN, id, initial + sign * delta)
  }
  const up = () => {
    dragging.value = null
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}

function keyResize(id: Pane, e: KeyboardEvent): void {
  const step = e.shiftKey ? 48 : 16
  const p = ui.panel(SCREEN, id)
  const grow = id === 'bottom' ? 'ArrowUp' : (id === 'left') !== rtl() ? 'ArrowRight' : 'ArrowLeft'
  const shrink = id === 'bottom' ? 'ArrowDown' : (id === 'left') !== rtl() ? 'ArrowLeft' : 'ArrowRight'
  if (e.key === grow) ui.setPanelSize(SCREEN, id, p.size + step)
  else if (e.key === shrink) ui.setPanelSize(SCREEN, id, p.size - step)
  else if (e.key === 'Enter') ui.togglePanel(SCREEN, id)
  else return
  e.preventDefault()
}

function toggle(id: Pane): void {
  ui.togglePanel(SCREEN, id)
}

const columns = computed(() => {
  const s = left.value.collapsed ? `${EDGE}px 0px` : `${left.value.size}px 1px`
  const e = right.value.collapsed ? `0px ${EDGE}px` : `1px ${right.value.size}px`
  return `${s} minmax(0, 1fr) ${e}`
})
const rows = computed(() => (bottom.value.collapsed ? `minmax(0, 1fr) 0px ${EDGE}px` : `minmax(0, 1fr) 1px ${bottom.value.size}px`))

defineExpose({ toggle })
</script>

<template>
  <div class="dock" :class="{ 'dock--dragging': dragging }" :style="{ gridTemplateColumns: columns }">
    <aside v-if="!left.collapsed" id="pa-pane-left" class="dock__pane dock__pane--start c1" :aria-label="labels.left"><slot name="start" :fold="() => toggle('left')" /></aside>
    <button v-else type="button" class="edge edge--v c1" aria-controls="pa-pane-left" aria-expanded="false" :title="`${labels.left} ([)`" data-testid="edge-left" @click="toggle('left')">
      <PanelLeftOpen :size="14" class="edge__icon flip" aria-hidden="true" />
      <span class="edge__label">{{ labels.left }}</span>
      <span class="edge__aside"><slot name="start-strip" /></span>
    </button>
    <div
      v-show="!left.collapsed"
      class="split split--col c2"
      role="separator"
      aria-orientation="vertical"
      aria-controls="pa-pane-left"
      :aria-label="`${t('common.resize')}: ${labels.left}`"
      :aria-valuenow="left.size"
      tabindex="0"
      @pointerdown="startDrag('left', $event)"
      @keydown="keyResize('left', $event)"
      @dblclick="toggle('left')"
    />

    <div class="dock__centre c3" :style="{ gridTemplateRows: rows }">
      <div class="dock__map r1"><slot /></div>
      <div
        v-show="!bottom.collapsed"
        class="split split--row r2"
        role="separator"
        aria-orientation="horizontal"
        aria-controls="pa-pane-bottom"
        :aria-label="`${t('common.resize')}: ${labels.bottom}`"
        :aria-valuenow="bottom.size"
        tabindex="0"
        @pointerdown="startDrag('bottom', $event)"
        @keydown="keyResize('bottom', $event)"
        @dblclick="toggle('bottom')"
      />
      <section v-if="!bottom.collapsed" id="pa-pane-bottom" class="dock__pane dock__pane--bottom r3" :aria-label="labels.bottom"><slot name="bottom" :fold="() => toggle('bottom')" /></section>
      <div v-else class="edge edge--h r3" data-testid="edge-bottom">
        <button type="button" class="edge__open" aria-controls="pa-pane-bottom" aria-expanded="false" :title="`${labels.bottom} (B)`" @click="toggle('bottom')">
          <PanelBottomOpen :size="14" class="edge__icon" aria-hidden="true" />
          <span class="edge__label">{{ labels.bottom }}</span>
        </button>
        <span class="edge__aside edge__aside--h"><slot name="bottom-strip" /></span>
      </div>
    </div>

    <div
      v-show="!right.collapsed"
      class="split split--col c4"
      role="separator"
      aria-orientation="vertical"
      aria-controls="pa-pane-right"
      :aria-label="`${t('common.resize')}: ${labels.right}`"
      :aria-valuenow="right.size"
      tabindex="0"
      @pointerdown="startDrag('right', $event)"
      @keydown="keyResize('right', $event)"
      @dblclick="toggle('right')"
    />
    <aside v-if="!right.collapsed" id="pa-pane-right" class="dock__pane dock__pane--end c5" :aria-label="labels.right"><slot name="end" :fold="() => toggle('right')" /></aside>
    <button v-else type="button" class="edge edge--v c5" aria-controls="pa-pane-right" aria-expanded="false" :title="`${labels.right} (])`" data-testid="edge-right" @click="toggle('right')">
      <PanelRightOpen :size="14" class="edge__icon flip" aria-hidden="true" />
      <span class="edge__label">{{ labels.right }}</span>
      <span class="edge__aside"><slot name="end-strip" /></span>
    </button>
  </div>
</template>

<style scoped>
.dock {
  display: grid;
  min-block-size: 0;
  block-size: 100%;
}
/* explicit placement: a hidden splitter (v-show) must never shift the panes into its track */
.c1 {
  grid-column: 1;
  grid-row: 1;
}
.c2 {
  grid-column: 2;
  grid-row: 1;
}
.c3 {
  grid-column: 3;
  grid-row: 1;
}
.c4 {
  grid-column: 4;
  grid-row: 1;
}
.c5 {
  grid-column: 5;
  grid-row: 1;
}
.r1 {
  grid-row: 1;
}
.r2 {
  grid-row: 2;
}
.r3 {
  grid-row: 3;
}
.dock__pane {
  min-inline-size: 0;
  min-block-size: 0;
  overflow: hidden;
  background: rgb(var(--v-theme-surface));
}
.dock__centre {
  display: grid;
  min-inline-size: 0;
  min-block-size: 0;
}
.dock__map {
  position: relative;
  min-inline-size: 0;
  min-block-size: 0;
  overflow: hidden;
}
.dock--dragging {
  user-select: none;
}
.dock--dragging :deep(canvas) {
  pointer-events: none;
}

/* a 1 px hairline with a 7 px grab area; the accent shows on hover, focus and drag */
.split {
  position: relative;
  z-index: 3;
  background: rgb(var(--v-theme-border));
  touch-action: none;
}
.split::before {
  content: '';
  position: absolute;
  inset: 0 -3px;
}
.split--row::before {
  inset: -3px 0;
}
.split--col {
  cursor: col-resize;
}
.split--row {
  cursor: row-resize;
}
.split:hover,
.split:focus-visible,
.dock--dragging .split:active {
  background: rgb(var(--v-theme-primary));
  outline: none;
  box-shadow: 0 0 0 1px rgb(var(--v-theme-primary));
}

/* a folded pane: a labelled strip on its edge that keeps a live summary */
.edge {
  display: flex;
  align-items: center;
  gap: 8px;
  min-inline-size: 0;
  min-block-size: 0;
  overflow: hidden;
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-ink-2));
}
.edge--v {
  flex-direction: column;
  justify-content: flex-start;
  padding-block: 10px;
  border-inline: 1px solid rgb(var(--v-theme-border));
}
.edge--v:hover,
.edge__open:hover {
  background: rgb(var(--v-theme-surface-variant));
  color: rgb(var(--v-theme-ink));
}
.edge--v .edge__label,
.edge--v .edge__aside {
  writing-mode: vertical-rl;
  white-space: nowrap;
}
.edge__icon {
  flex: none;
  color: rgb(var(--v-theme-primary));
}
.flip:dir(rtl) {
  transform: scaleX(-1);
}
.edge__label {
  font-size: var(--ia-fs-caption);
  font-weight: 600;
}
.edge__aside {
  display: flex;
  align-items: center;
  gap: 8px;
  color: rgb(var(--v-theme-ink-3));
  font-size: var(--ia-fs-caption);
}
.edge--h {
  border-block-start: 1px solid rgb(var(--v-theme-border));
  padding-inline-end: 8px;
}
.edge__open {
  display: flex;
  align-items: center;
  align-self: stretch;
  gap: 6px;
  padding-inline: 10px;
  border-inline-end: 1px solid rgb(var(--v-theme-border));
  color: inherit;
}
.edge__aside--h {
  flex: 1;
  min-inline-size: 0;
  overflow: hidden;
}
</style>
