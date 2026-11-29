<script setup lang="ts" generic="V extends string | number | boolean">
/**
 * Atlas's segmented control (Windows-like): a radio group of two to five choices with one tab stop. The arrow keys
 * move and choose in the reading direction, Home and End jump to the ends. A disabled choice says why in its title.
 * One switch style for every switch of views or values (issue 7).
 */
import { computed, ref } from 'vue'

export interface SegOption<T> {
  value: T
  label: string
  title?: string
  disabled?: boolean
  /** a scenario colour shown as a swatch (carriers) */
  swatch?: string
  /** a left-to-right run (frequencies, identifiers) */
  ltr?: boolean
}

const props = withDefaults(defineProps<{ modelValue: V; options: SegOption<V>[]; label: string; size?: 'sm' | 'md'; block?: boolean; testid?: string }>(), {
  size: 'md',
  block: false,
  testid: undefined,
})
const emit = defineEmits<{ 'update:modelValue': [value: V] }>()
const root = ref<HTMLElement | null>(null)
const enabled = computed(() => props.options.filter((o) => !o.disabled))
/** the tab stop: the chosen option, or the first enabled one when nothing (enabled) is chosen */
const stop = computed(() => (enabled.value.some((o) => o.value === props.modelValue) ? props.modelValue : enabled.value[0]?.value))

function choose(v: V): void {
  if (v !== props.modelValue) emit('update:modelValue', v)
}

function onKey(e: KeyboardEvent): void {
  const rtl = getComputedStyle(root.value ?? document.documentElement).direction === 'rtl'
  const list = enabled.value
  const i = list.findIndex((o) => o.value === props.modelValue)
  let next: number
  if (e.key === 'ArrowRight') next = rtl ? i - 1 : i + 1
  else if (e.key === 'ArrowLeft') next = rtl ? i + 1 : i - 1
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = list.length - 1
  else return
  e.preventDefault()
  const o = list[(next + list.length) % list.length]
  if (!o) return
  choose(o.value)
  requestAnimationFrame(() => (root.value?.querySelector('[aria-checked="true"]') as HTMLElement | null)?.focus())
}
</script>

<template>
  <div ref="root" class="seg" :class="[`seg--${size}`, { 'seg--block': block }]" role="radiogroup" :aria-label="label" :data-testid="testid" @keydown="onKey">
    <button
      v-for="o in options"
      :key="String(o.value)"
      type="button"
      role="radio"
      class="seg__opt"
      :aria-checked="o.value === modelValue"
      :tabindex="o.value === stop ? 0 : -1"
      :disabled="o.disabled"
      :title="o.title ?? o.label"
      :data-value="String(o.value)"
      @click="choose(o.value)"
    >
      <span v-if="o.swatch" class="seg__sw" :style="{ background: o.swatch }" aria-hidden="true" />
      <bdi :dir="o.ltr ? 'ltr' : undefined" class="seg__text">{{ o.label }}</bdi>
    </button>
  </div>
</template>

<style scoped>
.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
  max-inline-size: 100%;
}
.seg--block {
  display: flex;
}
.seg--block .seg__opt {
  flex: 1;
}
.seg__opt {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-inline-size: 0;
  padding-inline: 10px;
  block-size: 28px;
  border-radius: 7px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.seg--sm .seg__opt {
  block-size: 24px;
  padding-inline: 8px;
  font-size: 0.75rem;
}
.seg__opt:hover:not(:disabled) {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.seg__opt[aria-checked='true'] {
  color: rgb(var(--v-theme-ink));
  font-weight: 600;
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: 0 0 0 1px rgba(var(--v-theme-border-strong), 0.6), 0 1px 2px rgb(0 0 0 / 0.08);
}
.seg__opt:disabled {
  color: rgb(var(--v-theme-ink-3));
  text-decoration: line-through;
  text-decoration-color: rgba(var(--v-theme-ink-3), 0.6);
}
.seg__opt:focus-visible {
  outline-offset: 1px;
}
.seg__opt:active:not(:disabled) {
  scale: 0.97;
}
.seg__sw {
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
  flex: none;
}
.seg__text {
  overflow: hidden;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}
@media (prefers-reduced-motion: reduce) {
  .seg__opt:active:not(:disabled) {
    scale: none;
  }
}
</style>
