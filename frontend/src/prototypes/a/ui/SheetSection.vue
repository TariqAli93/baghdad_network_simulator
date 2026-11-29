<script setup lang="ts">
/**
 * A group of a property sheet: an engraved header row (the group's name, a count, actions) and its rows. Every
 * group starts open (all parameters visible); folding one is a per-viewer convenience kept in this browser only.
 */
import { ChevronDown } from '@lucide/vue'
import { ref, watch } from 'vue'

const props = withDefaults(defineProps<{ title: string; id?: string; count?: string | number | null; tone?: 'plain' | 'warn' | 'bad'; flush?: boolean; closed?: boolean }>(), {
  id: undefined,
  count: null,
  tone: 'plain',
  flush: false,
  closed: false,
})

const KEY = 'bns-proto-a.sections'
function read(): Record<string, boolean> {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '{}') as unknown
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, boolean>) : {}
  } catch {
    return {}
  }
}
const remembered = props.id ? read()[props.id] : undefined
const open = ref(remembered ?? !props.closed)
watch(open, (o) => {
  if (!props.id) return
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...read(), [props.id]: o }))
  } catch {
    /* storage unavailable: folding lasts for this page only */
  }
})
</script>

<template>
  <section class="sec" :class="{ 'sec--closed': !open }" :data-section="id">
    <header class="sec__head">
      <button type="button" class="sec__toggle" :aria-expanded="open" @click="open = !open">
        <ChevronDown :size="13" class="sec__chev" aria-hidden="true" />
        <span class="legend sec__title" :class="`sec__title--${tone}`">{{ title }}</span>
        <span v-if="count !== null && count !== undefined" class="sec__count">{{ count }}</span>
      </button>
      <div class="sec__aside"><slot name="aside" /></div>
    </header>
    <div v-show="open" class="sec__body" :class="{ 'sec__body--flush': flush }"><slot /></div>
  </section>
</template>

<style scoped>
.sec + .sec {
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.sec__head {
  display: flex;
  align-items: center;
  gap: 4px;
  block-size: 26px;
  padding-inline: 6px;
}
.sec__toggle {
  display: flex;
  flex: 1;
  min-inline-size: 0;
  align-items: center;
  gap: 5px;
  block-size: 100%;
  text-align: start;
}
.sec__chev {
  flex: none;
  color: rgb(var(--v-theme-ink-3));
  transition: transform 120ms cubic-bezier(0.23, 1, 0.32, 1);
}
.sec--closed .sec__chev {
  transform: rotate(-90deg);
}
.sec--closed .sec__chev:dir(rtl) {
  transform: rotate(90deg);
}
.sec__title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sec__title--warn {
  color: rgb(var(--v-theme-warning));
}
.sec__title--bad {
  color: rgb(var(--v-theme-error));
}
.sec__count {
  font-family: var(--ia-mono);
  font-size: var(--ia-fs-caption);
  color: rgb(var(--v-theme-ink-3));
}
.sec__aside {
  display: flex;
  align-items: center;
  gap: 2px;
}
.sec__body {
  padding-block-end: 6px;
}
.sec__body--flush {
  padding-block-end: 0;
}
@media (prefers-reduced-motion: reduce) {
  .sec__chev {
    transition: none;
  }
}
</style>
