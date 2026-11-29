<script setup lang="ts">
/**
 * A control that can be legitimately unavailable, with the actual reason. While `reason` is set the slot receives
 * `disabled: true` (the caller binds it to its control) and the wrapper explains why: a tooltip on pointer hover
 * and keyboard focus (the wrapper takes focus, since a disabled control cannot) and the same text for screen
 * readers through aria-describedby. Vuetify's disabled buttons take no pointer events, so a title on the button
 * itself is never shown; this wrapper is what makes the reason visible.
 *
 * The reason names the prerequisite the user can act on ("Select at least one carrier"), never a development phase.
 * The reasons themselves are computed outside the component (features/<feature>/reasons.ts), so a redesign keeps them.
 * The wrapped control is never re-created when the reason comes or goes; the tooltip exists only while there is one.
 */
import { useId } from 'vue'

const props = defineProps<{ reason: string | null | undefined; block?: boolean }>()
const id = useId()
</script>

<template>
  <span
    class="explained"
    :class="{ 'explained--block': block, 'explained--off': !!props.reason }"
    :tabindex="props.reason ? 0 : undefined"
    :aria-describedby="props.reason ? id : undefined"
    :data-reason="props.reason || undefined"
  >
    <slot :disabled="!!props.reason" />
    <template v-if="props.reason">
      <span :id="id" class="tw:sr-only">{{ props.reason }}</span>
      <v-tooltip activator="parent" :text="props.reason" max-width="340" location="bottom" />
    </template>
  </span>
</template>

<style scoped>
.explained {
  display: inline-flex;
  flex-shrink: 0;
  border-radius: 8px;
}
.explained--block {
  display: flex;
}
.explained--off {
  cursor: not-allowed;
}
/* the wrapper takes focus while the control is unavailable: the global focus ring, at the control's radius */
.explained--off:focus-visible {
  outline-offset: 2px;
}
</style>
