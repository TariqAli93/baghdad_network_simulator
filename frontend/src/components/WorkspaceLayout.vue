<script setup lang="ts">
/**
 * The engineering workspace: start panel, central viewport, end panel (inspector) and bottom drawer, each
 * resizable (pointer drag or arrow keys on the splitter) and collapsible; sizes persist per screen.
 * "start"/"end" follow the reading direction: in Arabic the network panel is on the right.
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { useUiStore } from '@/stores/ui'

const props = withDefaults(defineProps<{ screen: string; start?: boolean; end?: boolean; bottom?: boolean; sizes?: Partial<Record<'left' | 'right' | 'bottom', number>> }>(), {
  start: true,
  end: true,
  bottom: true,
  sizes: undefined,
})

const ui = useUiStore()
const { t } = useI18n()
const left = computed(() => ui.panel(props.screen, 'left', props.sizes))
const right = computed(() => ui.panel(props.screen, 'right', props.sizes))
const drawer = computed(() => ui.panel(props.screen, 'bottom', props.sizes))
const dragging = ref<null | 'left' | 'right' | 'bottom'>(null)

function rtl(): boolean {
  return document.documentElement.dir === 'rtl'
}

function startDrag(id: 'left' | 'right' | 'bottom', e: PointerEvent): void {
  const el = e.currentTarget as HTMLElement
  el.setPointerCapture(e.pointerId)
  dragging.value = id
  const origin = id === 'bottom' ? e.clientY : e.clientX
  const initial = ui.panel(props.screen, id).size
  const move = (ev: PointerEvent) => {
    const delta = (id === 'bottom' ? ev.clientY : ev.clientX) - origin
    // start panel grows towards the reading direction's end; end panel and drawer grow inwards
    const sign = id === 'bottom' ? -1 : (id === 'left') !== rtl() ? 1 : -1
    ui.setPanelSize(props.screen, id, initial + sign * delta)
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

function keyResize(id: 'left' | 'right' | 'bottom', e: KeyboardEvent): void {
  const step = e.shiftKey ? 48 : 16
  const p = ui.panel(props.screen, id)
  const grow = id === 'bottom' ? ['ArrowUp'] : (id === 'left') !== rtl() ? ['ArrowRight'] : ['ArrowLeft']
  const shrink = id === 'bottom' ? ['ArrowDown'] : (id === 'left') !== rtl() ? ['ArrowLeft'] : ['ArrowRight']
  if (grow.includes(e.key)) ui.setPanelSize(props.screen, id, p.size + step)
  else if (shrink.includes(e.key)) ui.setPanelSize(props.screen, id, p.size - step)
  else if (e.key === 'Enter') ui.togglePanel(props.screen, id)
  else return
  e.preventDefault()
}

const columns = computed(() => {
  const s = props.start && !left.value.collapsed ? `${left.value.size}px 5px` : '0 0'
  const e = props.end && !right.value.collapsed ? `5px ${right.value.size}px` : '0 0'
  return `${s} minmax(0, 1fr) ${e}`
})
const rows = computed(() =>
  props.bottom && !drawer.value.collapsed ? `minmax(0, 1fr) 5px ${drawer.value.size}px` : 'minmax(0, 1fr) 0 0',
)
</script>

<template>
  <div class="ws tw:grid tw:h-full tw:min-h-0" :class="{ 'ws--dragging': dragging }" :style="{ gridTemplateColumns: columns }">
    <aside v-if="start" v-show="!left.collapsed" class="ws__panel tw:min-h-0 tw:min-w-0 tw:overflow-hidden tw:border-e tw:border-line tw:bg-surface">
      <slot name="start" />
    </aside>
    <div
      v-if="start"
      v-show="!left.collapsed"
      class="ws__split ws__split--col"
      role="separator"
      aria-orientation="vertical"
      :aria-label="t('common.resize')"
      :aria-valuenow="left.size"
      tabindex="0"
      @pointerdown="startDrag('left', $event)"
      @keydown="keyResize('left', $event)"
      @dblclick="ui.togglePanel(screen, 'left')"
    />
    <div class="ws__centre tw:grid tw:min-h-0 tw:min-w-0" :style="{ gridTemplateRows: rows }">
      <div class="tw:relative tw:min-h-0 tw:min-w-0"><slot /></div>
      <div
        v-if="bottom"
        v-show="!drawer.collapsed"
        class="ws__split ws__split--row"
        role="separator"
        aria-orientation="horizontal"
        :aria-label="t('common.resize')"
        :aria-valuenow="drawer.size"
        tabindex="0"
        @pointerdown="startDrag('bottom', $event)"
        @keydown="keyResize('bottom', $event)"
        @dblclick="ui.togglePanel(screen, 'bottom')"
      />
      <section v-if="bottom" v-show="!drawer.collapsed" class="tw:min-h-0 tw:overflow-hidden tw:border-t tw:border-line tw:bg-surface">
        <slot name="bottom" />
      </section>
    </div>
    <div
      v-if="end"
      v-show="!right.collapsed"
      class="ws__split ws__split--col"
      role="separator"
      aria-orientation="vertical"
      :aria-label="t('common.resize')"
      :aria-valuenow="right.size"
      tabindex="0"
      @pointerdown="startDrag('right', $event)"
      @keydown="keyResize('right', $event)"
      @dblclick="ui.togglePanel(screen, 'right')"
    />
    <aside v-if="end" v-show="!right.collapsed" class="ws__panel tw:min-h-0 tw:min-w-0 tw:overflow-hidden tw:border-s tw:border-line tw:bg-surface">
      <slot name="end" />
    </aside>
  </div>
</template>

<style scoped>
.ws__split {
  position: relative;
  background: transparent;
  touch-action: none;
  z-index: 2;
}
.ws__split--col {
  cursor: col-resize;
  margin-inline: -2px;
}
.ws__split--row {
  cursor: row-resize;
  margin-block: -2px;
}
.ws__split:hover,
.ws__split:focus-visible,
.ws--dragging .ws__split:active {
  background: rgb(var(--v-theme-primary) / 0.35);
}
.ws--dragging {
  user-select: none;
}
.ws--dragging :deep(canvas) {
  pointer-events: none;
}
</style>
