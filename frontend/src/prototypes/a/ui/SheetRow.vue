<script setup lang="ts">
/**
 * One label/value row of a property sheet: the label on the reading direction's start (engineering forms read label →
 * value), the value or its field on the end, an inline message below when the value is refused.
 */
defineProps<{ label: string; for?: string; hint?: string; message?: string | null; tone?: 'bad' | 'warn' | null; dim?: boolean }>()
</script>

<template>
  <div class="row" :class="{ 'row--dim': dim }">
    <label v-if="$props.for" class="row__label" :for="$props.for" :title="hint ?? label">{{ label }}</label>
    <span v-else class="row__label" :title="hint ?? label">{{ label }}</span>
    <div class="row__value"><slot /></div>
    <p v-if="message" class="row__msg" :class="`row__msg--${tone ?? 'bad'}`" role="alert">{{ message }}</p>
  </div>
</template>

<style scoped>
.row {
  display: grid;
  grid-template-columns: minmax(0, 44fr) minmax(0, 56fr);
  align-items: center;
  column-gap: 8px;
  min-block-size: 26px;
  padding-inline: 10px 8px;
}
.row:hover {
  background: color-mix(in srgb, rgb(var(--v-theme-ink)) 2.5%, transparent);
}
/* a long label wraps to a second line rather than losing its meaning; the full text stays the tooltip */
.row__label {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
  padding-block: 3px;
  color: rgb(var(--v-theme-ink-2));
  line-height: 1.3;
}
.row__value {
  display: flex;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
}
.row--dim .row__label,
.row--dim .row__value {
  opacity: 0.6;
}
.row__msg {
  grid-column: 1 / -1;
  margin: 2px 0 4px;
  padding-inline-start: 8px;
  border-inline-start: 2px solid rgb(var(--v-theme-error));
  font-size: var(--ia-fs-caption);
  line-height: 1.4;
  color: rgb(var(--v-theme-ink));
  text-wrap: pretty;
}
.row__msg--warn {
  border-color: rgb(var(--v-theme-warning));
}
</style>
