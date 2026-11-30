<script setup lang="ts">
/**
 * Research status (legacy Research status page): the study district's dataset, the configuration and the validation
 * state, the readiness indicators and the general limitations, all from the core (GET /api/v1/projects/research-status:
 * bns.app.research_status, bns.analysis.readiness) with the legacy wording (bns.i18n) in the interface language.
 * Information only: none of it blocks a simulation; a run's standing is its own classification.
 */
import { CircleCheck, CircleDashed, CircleX } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { useGetResearchStatus } from '@/api/generated/projects/projects'
import QueryState from '@/features/projects/QueryState.vue'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const ui = useUiStore()
const status = useGetResearchStatus(computed(() => ({ lang: ui.lang })), { query: { staleTime: 60_000 } })
const s = computed(() => status.data.value ?? null)
const OK = new Set(['Completed', 'Ready', 'Research Baseline', 'Synthetic Data Complete'])
function tone(state: string): 'ok' | 'bad' | 'warn' {
  if (OK.has(state)) return 'ok'
  if (state === 'Incomplete data') return 'bad'
  return 'warn'
}
const glyph = { ok: CircleCheck, bad: CircleX, warn: CircleDashed }
const facts = computed(() =>
  s.value
    ? [
        { id: 'dataset', title: t('projects.status.dataset'), text: s.value.dataset.text, tone: tone(s.value.dataset.state), state: s.value.dataset.state },
        { id: 'configuration', title: t('projects.status.configuration'), text: s.value.configuration.text, tone: tone(s.value.configuration.state), state: s.value.configuration.state },
        { id: 'validation', title: t('projects.status.validation'), text: s.value.validation.text, tone: s.value.validation.done ? ('ok' as const) : ('warn' as const), state: String(s.value.validation.done) },
        { id: 'classification', title: t('projects.status.classification'), text: s.value.classification_text, tone: null, state: null },
      ]
    : [],
)
</script>

<template>
  <div class="rs" data-testid="research-status">
    <QueryState :loading="status.isLoading.value" :error="status.error.value" compact @retry="status.refetch()" />
    <template v-if="s">
      <p class="rs__lead">
        {{ t('projects.status.area') }} <bdi dir="auto" class="rs__strong">{{ s.area.label }}</bdi>
        <template v-if="s.area.receiver_area_m"> · <bdi dir="ltr" class="num">{{ s.area.receiver_area_m.map((v) => v / 1000).join(' × ') }} km</bdi></template>
        · {{ t('projects.status.primary') }} <bdi dir="ltr" class="rs__id">{{ s.area.variant }}</bdi>
      </p>
      <p class="at-note">{{ s.note }}</p>

      <dl class="rs__facts">
        <div
          v-for="f in facts"
          :key="f.id"
          class="rs__fact"
          :data-testid="f.id === 'classification' ? undefined : `status-${f.id}`"
          :data-state="f.id === 'validation' ? undefined : (f.state ?? undefined)"
          :data-done="f.id === 'validation' ? f.state : undefined"
        >
          <dt>
            <component :is="glyph[f.tone]" v-if="f.tone" :size="15" class="rs__glyph" :class="`rs__glyph--${f.tone}`" aria-hidden="true" />
            {{ f.title }}
          </dt>
          <dd>{{ f.text }}</dd>
        </div>
      </dl>

      <h4 class="rs__head">{{ t('projects.status.indicators') }}</h4>
      <div class="tbl-wrap">
        <table class="at-table rs__table" data-testid="readiness-table">
          <thead>
            <tr>
              <th>{{ t('projects.status.item') }}</th>
              <th>{{ t('projects.status.state') }}</th>
              <th>{{ t('projects.status.details') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="i in s.indicators" :key="i.id" :data-indicator="i.id" :data-state="i.state">
              <td>{{ i.title }}</td>
              <td class="rs__state" :class="`rs__state--${tone(i.state)}`">
                <component :is="glyph[tone(i.state)]" :size="14" aria-hidden="true" />{{ i.state_text }}
              </td>
              <td class="rs__detail" dir="ltr" lang="en">{{ i.detail }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <h4 class="rs__head">{{ t('projects.status.limitations') }}</h4>
      <ul class="rs__limits" data-testid="status-limitations">
        <li v-for="l in s.limitations" :key="l.key">{{ l.text }}</li>
      </ul>
    </template>
  </div>
</template>

<style scoped>
.rs {
  display: grid;
  gap: 12px;
}
.rs__lead {
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink-2));
}
.rs__strong {
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.rs__id {
  font-size: 0.8125rem;
}
.rs__facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(16rem, 1fr));
  gap: 0;
  margin-block: 4px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.rs__fact {
  display: grid;
  align-content: start;
  gap: 4px;
  padding-block: 12px;
  padding-inline-end: 16px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.rs__fact dt {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink-2));
}
.rs__fact dd {
  margin: 0;
  font-size: 0.875rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink));
  text-wrap: pretty;
}
html[lang='ar'] .rs__fact dd {
  line-height: 1.6;
}
.rs__glyph--ok,
.rs__state--ok {
  color: rgb(var(--v-theme-success));
}
.rs__glyph--warn,
.rs__state--warn {
  color: rgb(var(--v-theme-warning));
}
.rs__glyph--bad,
.rs__state--bad {
  color: rgb(var(--v-theme-error));
}
.rs__head {
  margin-block-start: 8px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.tbl-wrap {
  overflow-x: auto;
}
.rs__table td {
  vertical-align: top;
}
.rs__state {
  font-weight: 500;
  white-space: nowrap;
}
.rs__state > svg {
  margin-inline-end: 6px;
  vertical-align: -2px;
}
.rs__detail {
  min-inline-size: 16rem;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
}
.rs__limits {
  display: grid;
  gap: 6px;
  margin: 0;
  padding-inline-start: 20px;
  font-size: 0.875rem;
  color: rgb(var(--v-theme-ink-2));
}
</style>
