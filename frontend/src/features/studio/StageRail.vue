<script setup lang="ts">
/**
 * The Studio's workflow rail (Atlas): Area → Stations → Carriers → Simulate → Results, each with its state (done,
 * stale, running, not started; stages.ts derives them from the studio's own state) and its errors as a count. The
 * stage being worked on is the current one (ink pill, aria-current="step"); choosing it again folds or opens its sheet.
 * The rail is the Studio's own workflow, not the application's navigation.
 */
import { Check, Clock3, LoaderCircle } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { STAGES, type StageId, type StageState } from '@/features/studio/stages'

const props = defineProps<{ stage: StageId; states: Record<StageId, StageState>; issues: Record<StageId, number> }>()
const emit = defineEmits<{ stage: [id: StageId] }>()
const { t } = useI18n()

function title(id: StageId): string {
  const state = id === props.stage ? t('studio.stage.current') : t(`studio.stage.state.${props.states[id]}`)
  const issues = props.issues[id] ? ` · ${t('studio.stage.issues', { n: props.issues[id] })}` : ''
  return `${t(`studio.stage.${id}`)} · ${state}${issues}`
}
</script>

<template>
  <nav class="rail" :aria-label="t('studio.stage.label')" data-testid="stage-rail">
    <ol class="rail__list">
      <li v-for="(id, i) in STAGES" :key="id" class="rail__item">
        <span v-if="i > 0" class="rail__link" :class="{ 'rail__link--done': states[STAGES[i - 1]!] === 'done' }" aria-hidden="true" />
        <button
          type="button"
          class="rail__step"
          :class="[`rail__step--${states[id]}`, { 'rail__step--current': id === stage }]"
          :aria-current="id === stage ? 'step' : undefined"
          :title="title(id)"
          :data-testid="`stage-${id}`"
          :data-state="states[id]"
          @click="emit('stage', id)"
        >
          <span class="rail__mark" aria-hidden="true">
            <Check v-if="states[id] === 'done'" :size="12" :stroke-width="3" />
            <Clock3 v-else-if="states[id] === 'stale'" :size="12" :stroke-width="2.6" />
            <LoaderCircle v-else-if="states[id] === 'running'" :size="12" :stroke-width="2.6" class="at-spin" />
            <span v-else class="rail__num">{{ i + 1 }}</span>
          </span>
          <span class="rail__label">{{ t(`studio.stage.${id}`) }}</span>
          <span v-if="issues[id]" class="rail__issues" aria-hidden="true">{{ issues[id] }}</span>
          <span class="tw:sr-only">{{ id === stage ? t('studio.stage.current') : t(`studio.stage.state.${states[id]}`) }}<template v-if="issues[id]">, {{ t('studio.stage.issues', { n: issues[id] }) }}</template></span>
        </button>
      </li>
    </ol>
  </nav>
</template>

<style scoped>
.rail {
  min-inline-size: 0;
}
.rail__list {
  display: flex;
  align-items: center;
}
.rail__item {
  display: flex;
  align-items: center;
}
.rail__link {
  inline-size: 14px;
  block-size: 2px;
  border-radius: 1px;
  background: rgb(var(--v-theme-border-strong));
}
.rail__link--done {
  background: rgb(var(--v-theme-ink-2));
}
.rail__step {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  block-size: 36px;
  padding-inline: 8px 12px;
  border-radius: 999px;
  font-size: 0.875rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  white-space: nowrap;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.rail__step:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.rail__step:active {
  scale: 0.97;
}
.rail__mark {
  display: grid;
  place-items: center;
  flex: none;
  inline-size: 22px;
  block-size: 22px;
  border-radius: 50%;
  color: rgb(var(--v-theme-ink-3));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-border-strong));
}
.rail__num {
  font-size: 0.75rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.rail__step--done .rail__mark {
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink-2));
  box-shadow: none;
}
.rail__step--stale .rail__mark {
  color: rgb(var(--v-theme-stale));
  background: rgba(var(--v-theme-stale), 0.12);
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-stale));
}
.rail__step--running .rail__mark {
  color: rgb(var(--v-theme-info));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-info));
}
.rail__step--current,
.rail__step--current:hover {
  font-weight: 600;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-ink));
}
.rail__step--current .rail__mark {
  color: rgb(var(--v-theme-surface));
  background: transparent;
  box-shadow: inset 0 0 0 1.5px rgba(var(--v-theme-surface), 0.7);
}
.rail__step--current.rail__step--done .rail__mark {
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
}
.rail__step--current.rail__step--stale .rail__mark {
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-stale));
  box-shadow: none;
}
.rail__step--current.rail__step--running .rail__mark {
  color: rgb(var(--v-theme-surface));
  box-shadow: inset 0 0 0 1.5px rgb(var(--v-theme-surface));
}
.rail__issues {
  display: grid;
  place-items: center;
  min-inline-size: 18px;
  block-size: 18px;
  padding-inline: 5px;
  border-radius: 999px;
  font-size: 0.6875rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: rgb(var(--v-theme-surface));
  background: rgb(var(--v-theme-error));
}
@media (max-width: 1499.98px) {
  .rail__step {
    padding-inline: 6px 10px;
    font-size: 0.8125rem;
  }
  .rail__link {
    inline-size: 8px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .rail__step:active {
    scale: none;
  }
}
</style>
