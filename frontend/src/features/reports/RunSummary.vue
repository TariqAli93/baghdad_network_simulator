<script setup lang="ts">
/**
 * What the report is, beside it (Reports aside): the run's scientific classification first — the badge by its exact
 * code, the recorded label and details as recorded (English), an invalidated run, the deviations from the research
 * baseline, the GlobalBuildingAtlas licence — then the run's facts, then the scientific limitations as the rendered
 * report states them (in the report's language; every report carries them).
 */
import { TriangleAlert } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { RunListItem } from '@/api/generated/model'
import ClassificationBadge from '@/components/ClassificationBadge.vue'
import type { ReportOutline } from '@/features/reports/outline'
import { identParts } from '@/features/reports/runText'
import { useIsolatedText } from '@/features/roadmap/useText'
import { stamp } from '@/lib/format'

defineProps<{ item: RunListItem; gba: boolean; notFit: boolean; outline: ReportOutline | null; loading: boolean }>()
const { t } = useI18n()
const ti = useIsolatedText()
</script>

<template>
  <div class="rs">
    <section class="at-sec" :aria-label="t('reports.classification')" data-testid="run-summary">
      <h2 class="at-sec__title">{{ t('reports.summary.title') }}</h2>
      <div><ClassificationBadge :result="item.classification.result" :label="item.classification.label" /></div>
      <p class="rs__label"><bdi dir="ltr" lang="en">{{ item.classification.label }}</bdi></p>
      <p v-if="item.classification.details" class="at-note"><bdi dir="ltr" lang="en">{{ item.classification.details }}</bdi></p>
      <p v-if="item.invalid" class="at-callout at-callout--bad rs__callout" role="alert" data-testid="run-invalid">
        <TriangleAlert :size="15" class="rs__glyph" aria-hidden="true" />
        <span>{{ t('reports.invalid') }} <bdi dir="ltr" lang="en">{{ item.invalid_reason }}</bdi></span>
      </p>
      <p v-if="item.classification.deviations.length" class="at-callout at-callout--warn rs__callout" data-testid="run-deviations">
        <span>{{ t('reports.deviations') }} <bdi dir="ltr" lang="en">{{ item.classification.deviations.join('; ') }}</bdi></span>
      </p>
      <p v-if="gba" class="at-callout at-callout--warn rs__callout" data-testid="run-gba">
        <TriangleAlert :size="15" class="rs__glyph" aria-hidden="true" />
        <span>{{ ti('reports.gba') }}</span>
      </p>
      <dl class="at-rows">
        <div>
          <dt>{{ t('reports.facts.kind') }}</dt>
          <dd><bdi dir="ltr">{{ item.kind }}</bdi></dd>
        </div>
        <div>
          <dt>{{ t('reports.facts.dataset') }}</dt>
          <dd>
            <bdi dir="ltr" class="rs__ident"><template v-for="(p, i) in identParts(item.area)" :key="`a${i}`">{{ p }}<wbr /></template> / <template v-for="(p, i) in identParts(item.variant)" :key="`v${i}`">{{ p }}<wbr /></template></bdi>
          </dd>
        </div>
        <div>
          <dt>{{ t('reports.facts.profile') }}</dt>
          <dd><bdi dir="ltr">{{ item.profile ?? '—' }} · {{ item.backend.toUpperCase() }}</bdi></dd>
        </div>
        <div>
          <dt>{{ t('reports.facts.created') }}</dt>
          <dd><bdi dir="ltr" class="rs__num">{{ stamp(item.created_utc) }} UTC</bdi></dd>
        </div>
        <div v-if="notFit">
          <dt>{{ t('reports.facts.research') }}</dt>
          <dd class="rs__quiet">{{ t('reports.facts.notFit') }}</dd>
        </div>
      </dl>
    </section>

    <section class="at-sec" aria-labelledby="rep-lim" data-testid="report-limitations">
      <h2 id="rep-lim" class="at-sec__title">{{ t('reports.limitations.title') }}</h2>
      <p v-if="loading" class="at-note" role="status">{{ t('reports.preview.loading') }}</p>
      <p v-else-if="!outline?.limitations.length" class="at-note">{{ t('reports.limitations.none') }}</p>
      <ul v-else class="rs__lim" :lang="outline.lang" :dir="outline.lang === 'ar' ? 'rtl' : 'ltr'">
        <li v-for="(l, i) in outline.limitations" :key="i">{{ l }}</li>
      </ul>
      <p class="at-note">{{ t('reports.limitations.source') }}</p>
    </section>
  </div>
</template>

<style scoped>
.rs__label {
  font-size: 0.8125rem;
  line-height: 1.45;
  font-weight: 600;
  color: rgb(var(--v-theme-ink));
}
.rs__callout {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 0.8125rem;
}
.rs__glyph {
  flex: none;
  margin-block-start: 2px;
}
/* identifiers wrap only at their separators (<wbr> after _, - and +), never mid-word */
.rs__ident {
  overflow-wrap: normal;
}
.rs__num {
  font-variant-numeric: tabular-nums;
}
.rs__quiet {
  color: rgb(var(--v-theme-ink-2));
  font-weight: 400;
}
.rs__lim {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.rs__lim li {
  position: relative;
  padding-inline-start: 14px;
  font-size: 0.8125rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink));
  text-wrap: pretty;
}
.rs__lim li:lang(ar) {
  line-height: 1.7;
}
/* a small amber square: each line is a caution the result carries */
.rs__lim li::before {
  content: '';
  position: absolute;
  inset-inline-start: 2px;
  inset-block-start: 0.62em;
  inline-size: 5px;
  block-size: 5px;
  border-radius: 1px;
  background: rgb(var(--v-theme-warning));
}
</style>
