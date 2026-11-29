<script setup lang="ts">
/**
 * Atlas's layout for the screens that are not map-first (Projects, Reports, Roadmap): pages of an atlas on the
 * limestone ground, not a grid of cards. Up to three sheets side by side, 12 px apart and off the edges:
 *
 * - `index` (start side): what the page is chosen from — the project register, a report's outline, the roadmap's
 *   sections; it scrolls on its own and keeps its place.
 * - the page (default slot) with its head: an eyebrow (`kicker`), the subject as the heading, one line of
 *   description, the page's actions and a meta row (classification, dates). The body is a reading column capped at
 *   `measure` and scrolls under the head.
 * - `aside` (end side): the details of what is selected on the page (an inspector, an export panel).
 *
 * The shell's top bar names the screen (h1); the page heading is the subject (h2). Columns follow the reading
 * direction (the index is on the right in Arabic). Below 1200 px the aside moves under the page.
 */
withDefaults(defineProps<{ title?: string | null; kicker?: string | null; description?: string | null; index?: number; aside?: number; measure?: number; testid?: string }>(), {
  title: null,
  kicker: null,
  description: null,
  index: 264,
  aside: 340,
  measure: 1120,
  testid: undefined,
})
</script>

<template>
  <div class="folio" :class="{ 'folio--index': $slots.index, 'folio--aside': $slots.aside }" :style="{ '--folio-index': `${index}px`, '--folio-aside': `${aside}px`, '--folio-measure': `${measure}px` }" :data-testid="testid">
    <div v-if="$slots.index" class="folio__index folio__sheet" data-pane="index">
      <slot name="index" />
    </div>
    <section class="folio__page folio__sheet" data-pane="page" :aria-label="title ?? undefined">
      <header v-if="title || kicker || $slots.head || $slots.actions" class="folio__head">
        <div class="folio__titles">
          <p v-if="kicker" class="folio__kicker">{{ kicker }}</p>
          <slot name="head">
            <h2 v-if="title" class="folio__title"><bdi dir="auto">{{ title }}</bdi></h2>
          </slot>
          <p v-if="description" class="folio__description">{{ description }}</p>
          <div v-if="$slots.meta" class="folio__meta"><slot name="meta" /></div>
        </div>
        <div v-if="$slots.actions" class="folio__actions"><slot name="actions" /></div>
      </header>
      <div class="folio__body">
        <div class="folio__column"><slot /></div>
      </div>
    </section>
    <aside v-if="$slots.aside" class="folio__aside folio__sheet" data-pane="aside">
      <slot name="aside" />
    </aside>
  </div>
</template>

<style scoped>
.folio {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--bns-gap, 12px);
  block-size: 100%;
  min-block-size: 0;
  padding: var(--bns-gap, 12px);
  background: rgb(var(--v-theme-background));
}
.folio--index {
  grid-template-columns: var(--folio-index) minmax(0, 1fr);
}
.folio--aside {
  grid-template-columns: minmax(0, 1fr) var(--folio-aside);
}
.folio--index.folio--aside {
  grid-template-columns: var(--folio-index) minmax(0, 1fr) var(--folio-aside);
}
.folio__sheet {
  display: flex;
  flex-direction: column;
  min-block-size: 0;
  min-inline-size: 0;
  border-radius: 12px;
  color: rgb(var(--v-theme-ink));
  background: rgb(var(--v-theme-surface));
  box-shadow: var(--bns-elev-1);
  overflow: hidden;
}
.folio__index,
.folio__aside {
  overflow: auto;
  overscroll-behavior: contain;
}
.folio__head {
  display: flex;
  flex: none;
  align-items: flex-start;
  gap: 16px;
  padding: 20px 24px 16px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.folio__titles {
  display: grid;
  flex: 1;
  gap: 4px;
  min-inline-size: 0;
}
.folio__kicker {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.folio__title {
  font-size: 1.25rem;
  line-height: 1.3;
  font-weight: 600;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}
.folio__description {
  max-inline-size: 75ch;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink-2));
  text-wrap: pretty;
}
.folio__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-block-start: 6px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.folio__actions {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.folio__body {
  flex: 1;
  min-block-size: 0;
  overflow: auto;
  overscroll-behavior: contain;
}
.folio__column {
  max-inline-size: var(--folio-measure);
  padding: 16px 24px 24px;
}
@media (max-width: 1199.98px) {
  .folio--aside,
  .folio--index.folio--aside {
    grid-template-columns: var(--folio-index) minmax(0, 1fr);
    grid-auto-rows: minmax(0, 1fr);
  }
  .folio--aside:not(.folio--index) {
    grid-template-columns: minmax(0, 1fr);
  }
  .folio__aside {
    grid-column: 1 / -1;
  }
}
</style>
