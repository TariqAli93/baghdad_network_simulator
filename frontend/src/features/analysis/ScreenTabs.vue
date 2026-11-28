<script setup lang="ts" generic="T extends string">
/**
 * Screen-level tabs for the top bar (44 px): a tablist with an underline on the bar's bottom edge. Arrow keys move
 * between tabs in reading order (right-to-left in Arabic), Home/End jump to the ends.
 */
import { nextTick, ref } from 'vue'

const props = defineProps<{ modelValue: T; tabs: { value: T; label: string }[]; label: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: T] }>()
const buttons = ref<HTMLButtonElement[]>([])

function onKey(e: KeyboardEvent, i: number): void {
  const rtl = document.documentElement.dir === 'rtl'
  const n = props.tabs.length
  let next = -1
  if (e.key === (rtl ? 'ArrowLeft' : 'ArrowRight')) next = (i + 1) % n
  else if (e.key === (rtl ? 'ArrowRight' : 'ArrowLeft')) next = (i - 1 + n) % n
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = n - 1
  if (next < 0) return
  e.preventDefault()
  emit('update:modelValue', props.tabs[next]!.value)
  void nextTick(() => buttons.value[next]?.focus())
}
</script>

<template>
  <div class="tw:flex tw:h-11 tw:shrink-0 tw:items-stretch" role="tablist" :aria-label="label">
    <button
      v-for="(tab, i) in tabs"
      :key="tab.value"
      ref="buttons"
      type="button"
      role="tab"
      class="stab tw:px-3 tw:text-xs tw:font-medium"
      :class="{ 'stab--on': tab.value === modelValue }"
      :aria-selected="tab.value === modelValue"
      :tabindex="tab.value === modelValue ? 0 : -1"
      @click="emit('update:modelValue', tab.value)"
      @keydown="onKey($event, i)"
    >
      {{ tab.label }}
    </button>
  </div>
</template>

<style scoped>
.stab {
  color: rgb(var(--v-theme-ink-2));
  box-shadow: inset 0 -2px 0 transparent;
  white-space: nowrap;
}
.stab:hover {
  color: rgb(var(--v-theme-ink));
}
.stab--on {
  color: rgb(var(--v-theme-ink));
  box-shadow: inset 0 -2px 0 rgb(var(--v-theme-primary));
}
.stab:focus-visible {
  outline-offset: -2px;
}
</style>
