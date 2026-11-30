<script setup lang="ts">
/**
 * Project archives (.bnsproj) in the Data dialog: export one study area (chosen here) and import an archive after
 * checking it. The same panels open from the Projects screen (Import, Export) with that screen's project.
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import ToolbarSelect from '@/components/ToolbarSelect.vue'
import ArchiveExport from '@/features/data/ArchiveExport.vue'
import ArchiveImport from '@/features/data/ArchiveImport.vue'

const { t } = useI18n()
const areas = useListStudyAreas({ query: { staleTime: 60_000 } })
const area = ref<string | null>(null)
watch(
  () => areas.data.value,
  (list) => {
    if (list?.length && !area.value) area.value = (list.find((a) => a.role === 'study district') ?? list[0])!.name
  },
  { immediate: true },
)
const areaOptions = computed(() => (areas.data.value ?? []).map((a) => ({ value: a.name, title: a.name, ltr: true })))
</script>

<template>
  <div class="ap" data-testid="archive-panel">
    <section class="ap__sec" aria-labelledby="ar-exp">
      <h3 id="ar-exp" class="ap__title">{{ t('data.archives.export') }}</h3>
      <ArchiveExport :area="area">
        <template #area>
          <ToolbarSelect v-if="areaOptions.length" v-model="area" :options="areaOptions" :label="t('data.archives.area')" mono max-width="100%" />
        </template>
      </ArchiveExport>
    </section>
    <section class="ap__sec" aria-labelledby="ar-imp">
      <h3 id="ar-imp" class="ap__title">{{ t('data.archives.import') }}</h3>
      <ArchiveImport />
    </section>
  </div>
</template>

<style scoped>
.ap {
  display: grid;
}
.ap__sec {
  display: grid;
  gap: 12px;
  padding-block: 4px 20px;
}
.ap__sec + .ap__sec {
  padding-block-start: 18px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.ap__title {
  font-size: 1rem;
  font-weight: 600;
}
</style>
