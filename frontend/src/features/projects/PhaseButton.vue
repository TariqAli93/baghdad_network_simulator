<script setup lang="ts">
/**
 * An action that exists in the design but is not implemented in the prototype: shown disabled, still reachable
 * by keyboard and pointer so its tooltip can say in which phase it arrives.
 */
import type { Component } from 'vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = withDefaults(
  defineProps<{ label: string; phase: number; icon?: Component; iconOnly?: boolean; variant?: 'outlined' | 'text' | 'flat'; color?: string }>(),
  { icon: undefined, iconOnly: false, variant: 'outlined', color: undefined },
)
const { t } = useI18n()
const note = computed(() => t('common.comingInPhase', { phase: props.phase }))
</script>

<template>
  <v-tooltip :text="`${label} · ${note}`" max-width="320">
    <template #activator="{ props: tip }">
      <span
        v-bind="tip"
        role="button"
        tabindex="0"
        aria-disabled="true"
        :aria-label="`${label} (${note})`"
        class="phase-btn tw:inline-flex tw:shrink-0 tw:rounded-control"
      >
        <v-btn v-if="iconOnly" icon size="small" variant="text" disabled tabindex="-1" aria-hidden="true">
          <component :is="icon" :size="16" />
        </v-btn>
        <v-btn v-else disabled tabindex="-1" aria-hidden="true" :variant="variant" :color="color">
          <component :is="icon" v-if="icon" :size="15" class="tw:me-1.5" />{{ label }}
        </v-btn>
      </span>
    </template>
  </v-tooltip>
</template>

<style scoped>
.phase-btn {
  cursor: not-allowed;
}
</style>
