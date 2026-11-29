<script setup lang="ts">
/**
 * Which carrier the map and the results show: one radio group with one tab stop (the arrow keys move and choose in
 * the reading direction, Home / End), each choice the carrier's scenario colour and frequency. It wraps onto a second
 * line when an experiment has more carriers than fit (a custom carrier added beside the five presets), instead of
 * cutting frequencies short. Keys 1–5 choose too (the Studio's shortcuts).
 */
import { ref } from 'vue'

export interface CarrierChoice {
  value: string
  label: string
  title: string
  swatch: string
}

const props = defineProps<{ modelValue: string | null; options: CarrierChoice[]; label: string; testid?: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const root = ref<HTMLElement | null>(null)

function choose(v: string): void {
  if (v !== props.modelValue) emit('update:modelValue', v)
}

function onKey(e: KeyboardEvent): void {
  const rtl = getComputedStyle(root.value ?? document.documentElement).direction === 'rtl'
  const i = props.options.findIndex((o) => o.value === props.modelValue)
  let next: number
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (e.key === 'ArrowRight' && rtl) ? i - 1 : i + 1
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (e.key === 'ArrowLeft' && rtl) ? i + 1 : i - 1
  else if (e.key === 'Home') next = 0
  else if (e.key === 'End') next = props.options.length - 1
  else return
  e.preventDefault()
  const o = props.options[(next + props.options.length) % props.options.length]
  if (!o) return
  choose(o.value)
  requestAnimationFrame(() => (root.value?.querySelector('[aria-checked="true"]') as HTMLElement | null)?.focus())
}
</script>

<template>
  <div ref="root" class="cs" role="radiogroup" :aria-label="label" :data-testid="testid" @keydown="onKey">
    <button
      v-for="(o, i) in options"
      :key="o.value"
      type="button"
      role="radio"
      class="cs__opt"
      :aria-checked="o.value === modelValue"
      :tabindex="o.value === modelValue || (!options.some((x) => x.value === modelValue) && i === 0) ? 0 : -1"
      :title="o.title"
      :data-value="o.value"
      :data-carrier="o.value"
      @click="choose(o.value)"
    >
      <span class="cs__sw" :style="{ background: o.swatch }" aria-hidden="true" />
      <bdi dir="ltr" class="cs__text">{{ o.label }}</bdi>
    </button>
  </div>
</template>

<style scoped>
.cs {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  padding: 3px;
  border-radius: 10px;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1px rgb(var(--v-theme-border));
}
.cs__opt {
  display: inline-flex;
  flex: 1 0 auto;
  align-items: center;
  justify-content: center;
  gap: 5px;
  block-size: 26px;
  padding-inline: 8px;
  border-radius: 7px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.cs__opt:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.cs__opt[aria-checked='true'] {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface-bright));
  box-shadow: 0 0 0 1px rgba(var(--v-theme-border-strong), 0.6), 0 1px 2px rgb(0 0 0 / 0.08);
}
.cs__opt:focus-visible {
  outline-offset: 1px;
}
.cs__opt:active {
  scale: 0.97;
}
.cs__sw {
  flex: none;
  inline-size: 8px;
  block-size: 8px;
  border-radius: 50%;
}
.cs__text {
  font-variant-numeric: tabular-nums;
}
@media (prefers-reduced-motion: reduce) {
  .cs__opt:active {
    scale: none;
  }
}
</style>
