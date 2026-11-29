<script setup lang="ts">
/**
 * Atlas's on/off switch, in the Windows 11 proportions (40 × 20 track): a native button with role="switch", so it is
 * focusable, announced and toggled with Space or Enter. The state is never colour alone: the knob moves and the
 * track fills.
 */
const on = defineModel<boolean>({ required: true })
withDefaults(defineProps<{ label: string; showLabel?: boolean; disabled?: boolean; testid?: string }>(), { showLabel: false, disabled: false, testid: undefined })
</script>

<template>
  <button type="button" role="switch" class="tg" :class="{ 'tg--on': on }" :aria-checked="on" :aria-label="showLabel ? undefined : label" :disabled="disabled" :title="label" :data-testid="testid" @click="on = !on">
    <span class="tg__track" aria-hidden="true"><span class="tg__knob" /></span>
    <span v-if="showLabel" class="tg__label">{{ label }}</span>
  </button>
</template>

<style scoped>
.tg {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex: none;
  min-block-size: 32px;
  border-radius: 6px;
  font-size: 13px;
  color: rgb(var(--v-theme-ink));
}
.tg__track {
  position: relative;
  inline-size: 40px;
  block-size: 20px;
  border-radius: 999px;
  flex: none;
  background: rgb(var(--v-theme-surface-sunken));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-field-border));
  transition: background-color 150ms ease-out, box-shadow 150ms ease-out;
}
.tg__knob {
  position: absolute;
  inset-block-start: 4px;
  inset-inline-start: 4px;
  inline-size: 12px;
  block-size: 12px;
  border-radius: 50%;
  background: rgb(var(--v-theme-ink-2));
  transition: translate 150ms cubic-bezier(0.2, 0, 0, 1), background-color 150ms ease-out;
}
.tg--on .tg__track {
  background: rgb(var(--v-theme-primary));
  box-shadow: none;
}
.tg--on .tg__knob {
  translate: 20px 0;
  background: rgb(var(--v-theme-on-primary));
}
[dir='rtl'] .tg--on .tg__knob {
  translate: -20px 0;
}
.tg:hover:not(:disabled) .tg__track {
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-ink-2));
}
.tg--on:hover:not(:disabled) .tg__track {
  box-shadow: none;
  background: rgb(var(--v-theme-ink-2));
}
.tg:focus-visible {
  outline: 2px solid rgb(var(--v-theme-focus));
  outline-offset: 2px;
}
.tg:disabled {
  cursor: not-allowed;
}
.tg:disabled .tg__track {
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-border-strong));
}
.tg:disabled .tg__knob {
  background: rgb(var(--v-theme-border-strong));
}
@media (prefers-reduced-motion: reduce) {
  .tg__knob,
  .tg__track {
    transition: none;
  }
}
</style>
