<script setup lang="ts">
/**
 * One section style for Analysis and Network Planning (issue 7): a heading that names what the section holds, the
 * section's own controls at the heading's end, the content, and the notes that change how it reads. Sections follow
 * each other on hairlines. `dense` is the sheet size (13 px heading) for map sheets; the default is the page size of a
 * Folio (16 px). The heading is h3 by default: the shell names the screen (h1), a Folio page or a sheet its subject
 * (h2). The heading takes programmatic focus, so an outline can move the reader to it.
 */
withDefaults(defineProps<{ title: string; id?: string; level?: 2 | 3 | 4; dense?: boolean; testid?: string }>(), { id: undefined, level: 3, dense: false, testid: undefined })
</script>

<template>
  <section class="ans" :class="{ 'ans--dense': dense }" :aria-labelledby="id" :data-testid="testid">
    <div class="ans__head">
      <component :is="`h${level}`" :id="id" class="ans__title" tabindex="-1"><slot name="title">{{ title }}</slot></component>
      <div v-if="$slots.actions" class="ans__actions"><slot name="actions" /></div>
    </div>
    <slot />
    <div v-if="$slots.notes" class="ans__notes"><slot name="notes" /></div>
  </section>
</template>

<style scoped>
.ans {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  padding-block: 20px;
  min-inline-size: 0;
}
.ans + .ans {
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.ans:first-child {
  padding-block-start: 4px;
}
.ans--dense {
  gap: 10px;
  padding: 14px 16px;
}
.ans--dense:first-child {
  padding-block-start: 14px;
}
.ans__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  min-inline-size: 0;
}
.ans__title {
  flex: 1 1 auto;
  min-inline-size: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 1rem;
  line-height: 1.35;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
  text-wrap: balance;
  scroll-margin-block-start: 16px;
}
.ans__title:focus-visible {
  outline-offset: 4px;
}
.ans--dense .ans__title {
  font-size: 0.8125rem;
}
.ans__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.ans__notes {
  display: grid;
  gap: 4px;
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
:global(html[lang='ar']) .ans__notes {
  line-height: 1.6;
}
</style>
