<script setup lang="ts">
/**
 * Projects (spec v2.1 §2, screen 1). The list comes from the studio database (GET /api/v1/projects: one project
 * per study area with data, created by the legacy import); while the database holds none, from the configured
 * study areas. Experiments and runs are still read from their own files through the API; the legacy import panel
 * shows the last import's report and runs it again. Nothing here is computed or restored.
 */
import { CircleCheck, Download, ExternalLink, FolderInput, FolderPlus, MapPinned, Plus, RadioTower } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useListExperiments } from '@/api/generated/experiments/experiments'
import { useListJobs } from '@/api/generated/jobs/jobs'
import type { RunListItem } from '@/api/generated/model'
import { useListProjects } from '@/api/generated/projects/projects'
import { useListIncompleteRuns, useListRuns } from '@/api/generated/runs/runs'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import Qty from '@/components/Qty.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts, type Shortcut } from '@/composables/shortcuts'
import ExperimentTable from '@/features/projects/ExperimentTable.vue'
import IncompleteRuns from '@/features/projects/IncompleteRuns.vue'
import MigrationPanel from '@/features/projects/MigrationPanel.vue'
import PhaseButton from '@/features/projects/PhaseButton.vue'
import ProjectList from '@/features/projects/ProjectList.vue'
import QueryState from '@/features/projects/QueryState.vue'
import RunTable from '@/features/projects/RunTable.vue'
import { countsByArea, defaultRow, keyOf, receiverKm2, rowsFromAreas, rowsFromProjects } from '@/features/projects/util'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

const { t, te } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const router = useRouter()

const FIVE_MIN = { staleTime: 5 * 60_000 }
const areas = useListStudyAreas({ query: FIVE_MIN })
const experiments = useListExperiments({ query: { staleTime: 15_000 } })
const runs = useListRuns({ query: { staleTime: 15_000 } })
const incomplete = useListIncompleteRuns({ query: { staleTime: 60_000 } })
const presentation = useGetPresentation({ query: { staleTime: Infinity } })
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: (q) => (q.state.data?.some((j) => j.execution === 'Running') ? 2000 : 10_000) } })

const projects = useListProjects({ query: { staleTime: 15_000 } })

const areaList = computed(() => areas.data.value ?? [])
const counts = computed(() => countsByArea(areaList.value, experiments.data.value ?? [], runs.data.value ?? []))
// the database's projects once a legacy import created them; the configured study areas before
const fromDatabase = computed(() => (projects.data.value?.length ?? 0) > 0)
const rows = computed(() => (fromDatabase.value ? rowsFromProjects(projects.data.value ?? []) : rowsFromAreas(areaList.value, counts.value)))
const listLoading = computed(() => projects.isLoading.value || (!fromDatabase.value && areas.isLoading.value))
const listError = computed(() => (fromDatabase.value ? null : (areas.error.value ?? null)))
const selectedName = ref<string | null>(null)
watch(
  rows,
  (list) => {
    if (!selectedName.value || !list.some((r) => r.key === selectedName.value)) selectedName.value = defaultRow(list, ui.activeProject)?.key ?? null
  },
  { immediate: true },
)
const selectedRow = computed(() => rows.value.find((r) => r.key === selectedName.value) ?? null)
const area = computed(() => areaList.value.find((a) => a.name === selectedName.value) ?? null)
const areaExperiments = computed(() => (experiments.data.value ?? []).filter((e) => e.area === area.value?.name))
const areaRuns = computed(() => (runs.data.value ?? []).filter((r) => r.area === area.value?.name))
const invalidRuns = computed(() => areaRuns.value.filter((r) => r.invalid).length)
const colors = computed(() => presentation.data.value?.scenario_colors as Record<string, string> | undefined)
const isActive = computed(() => !!area.value && ui.activeProject === area.value.name)

function role(r: string): string {
  const k = `projects.role.${keyOf(r)}`
  return te(k) ? t(k) : r
}

function setActive(): void {
  if (area.value) ui.activeProject = area.value.name
}
function openStudio(experimentId?: string, runId?: string | null): void {
  if (!area.value) return
  ui.activeProject = area.value.name
  if (experimentId) {
    studio.experimentId = experimentId
    studio.runId = runId ?? null
  }
  void router.push('/studio')
}
function openRun(r: RunListItem): void {
  if (r.experiment_id) openStudio(r.experiment_id, r.run_id)
}
function openStudyArea(): void {
  if (!area.value) return
  ui.activeProject = area.value.name
  void router.push('/study-area')
}

// keyboard and palette (registered while this screen is shown); teleports render only then
const shown = useScreenActive()
const shortcuts: Shortcut[] = [{ keys: '[', run: () => ui.togglePanel('projects', 'left') }]
const commands = () => [
  { id: 'projects-set-active', label: t('projects.setActive'), icon: CircleCheck, run: setActive },
  { id: 'projects-open-studio', label: t('projects.openStudio'), icon: RadioTower, run: () => openStudio() },
  { id: 'projects-open-area', label: t('projects.openStudyArea'), icon: MapPinned, run: openStudyArea },
]
useShortcuts(shortcuts)
provideCommands(commands)
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <PhaseButton :label="t('projects.new')" :phase="2" :icon="Plus" />
        <PhaseButton :label="t('projects.import')" :phase="5" :icon="FolderInput" variant="text" />
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span>{{ t('projects.count', { n: rows.length }) }}</span>
      <span v-if="ui.activeProject" class="tw:truncate">
        {{ t('projects.isActive') }}: <bdi dir="ltr" class="mono">{{ ui.activeProject }}</bdi>
      </span>
    </Teleport>

    <WorkspaceLayout screen="projects" :end="false" :bottom="false">
      <template #start>
        <div class="tw:flex tw:h-full tw:min-h-0 tw:flex-col">
          <div class="tw:flex tw:h-[34px] tw:shrink-0 tw:items-center tw:justify-between tw:border-b tw:border-line tw:px-3">
            <h2 class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('nav.projects') }}</h2>
            <span class="num tw:text-2xs tw:text-ink-3">{{ rows.length }}</span>
          </div>
          <div class="tw:min-h-0 tw:flex-1 tw:overflow-auto">
            <QueryState :loading="listLoading" :error="listError" :empty="!rows.length" :empty-text="t('projects.noProjects')" compact @retry="areas.refetch()">
              <ProjectList :rows="rows" :selected="selectedName" :active="ui.activeProject" @select="(n) => (selectedName = n)" />
            </QueryState>
          </div>
          <p class="tw:shrink-0 tw:border-t tw:border-line tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">
            {{ fromDatabase ? t('projects.databaseNote') : t('projects.prototypeNote') }}
          </p>
        </div>
      </template>

      <div class="tw:absolute tw:inset-0 tw:overflow-auto tw:bg-surface">
        <header v-if="!area && selectedRow && !areas.isLoading.value" class="tw:border-b tw:border-line tw:px-4 tw:pt-3 tw:pb-3">
          <h2 class="tw:text-sm tw:font-semibold tw:text-ink"><bdi dir="ltr" class="mono">{{ selectedRow.name }}</bdi></h2>
          <p class="tw:mt-1.5 tw:text-2xs tw:text-warn">{{ t('projects.areaNotConfigured') }}</p>
        </header>
        <QueryState v-else-if="!area" :loading="areas.isLoading.value" :error="areas.error.value" :empty="true" :empty-text="t('projects.chooseProject')" @retry="areas.refetch()" />
        <template v-else>
          <header class="tw:border-b tw:border-line tw:px-4 tw:pt-3 tw:pb-3">
            <div class="tw:flex tw:flex-wrap tw:items-start tw:gap-x-6 tw:gap-y-3">
              <div class="tw:min-w-0 tw:flex-1 tw:basis-[28rem]">
                <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
                  <h2 class="tw:min-w-0 tw:truncate tw:text-sm tw:font-semibold tw:text-ink"><bdi dir="ltr" class="mono">{{ area.name }}</bdi></h2>
                  <span class="tag">{{ role(area.role) }}</span>
                  <span class="tag" :class="area.approved ? 'tag--ok' : ''">{{ area.approved ? t('projects.approved') : t('projects.notApproved') }}</span>
                  <span v-if="isActive" class="tag tag--accent">{{ t('projects.isActive') }}</span>
                </div>
                <p class="desc tw:mt-1.5 tw:text-xs tw:text-ink-2 tw:text-start" dir="ltr" lang="en">{{ area.description }}</p>
                <dl class="tw:mt-2 tw:flex tw:flex-wrap tw:gap-x-6 tw:gap-y-1 tw:text-2xs">
                  <div class="tw:flex tw:gap-1.5">
                    <dt class="tw:text-ink-3">{{ t('projects.facts.receiver') }}</dt>
                    <dd><Qty :value="receiverKm2(area)?.toFixed(2)" unit="km²" /> <bdi dir="ltr" class="num tw:text-ink-3">({{ area.receiver_area_m.join(' × ') }} m)</bdi></dd>
                  </div>
                  <div class="tw:flex tw:gap-1.5">
                    <dt class="tw:text-ink-3">{{ t('projects.facts.margin') }}</dt>
                    <dd><Qty :value="area.margin_m" unit="m" /></dd>
                  </div>
                  <div class="tw:flex tw:gap-1.5">
                    <dt class="tw:text-ink-3">{{ t('projects.facts.centre') }}</dt>
                    <dd><bdi dir="ltr" class="num mono">{{ area.center_lat.toFixed(4) }}°N {{ area.center_lon.toFixed(4) }}°E</bdi></dd>
                  </div>
                  <div class="tw:flex tw:gap-1.5">
                    <dt class="tw:text-ink-3">{{ t('projects.facts.snapshot') }}</dt>
                    <dd><bdi dir="ltr" class="mono">{{ area.snapshot }}</bdi></dd>
                  </div>
                  <div class="tw:flex tw:min-w-0 tw:gap-1.5">
                    <dt class="tw:shrink-0 tw:text-ink-3">{{ t('projects.facts.primaryVariant') }}</dt>
                    <dd class="tw:min-w-0 tw:truncate" :title="area.variants.join('\n')">
                      <bdi dir="ltr" class="mono">{{ area.primary_variant ?? '—' }}</bdi>
                      <span class="tw:text-ink-3"> · {{ t('projects.variantsCount', { n: area.variants.length }) }}</span>
                    </dd>
                  </div>
                </dl>
                <p v-if="!area.research_dataset" class="tw:mt-2 tw:flex tw:items-center tw:gap-1.5 tw:text-2xs tw:text-warn">{{ t('projects.developmentData') }}</p>
              </div>
              <div class="tw:flex tw:flex-wrap tw:items-center tw:gap-2">
                <v-btn v-if="!isActive" variant="outlined" :prepend-icon="CircleCheck" @click="setActive">{{ t('projects.setActive') }}</v-btn>
                <v-btn variant="text" :prepend-icon="MapPinned" @click="openStudyArea">{{ t('projects.openStudyArea') }}</v-btn>
                <v-btn color="primary" :prepend-icon="ExternalLink" @click="openStudio()">{{ t('projects.openStudio') }}</v-btn>
                <PhaseButton :label="t('projects.duplicate')" :phase="2" :icon="FolderPlus" variant="text" />
                <PhaseButton :label="t('projects.export')" :phase="5" :icon="Download" variant="text" />
              </div>
            </div>
          </header>

          <section class="tw:pb-2" aria-labelledby="prj-exp">
            <div class="tw:flex tw:items-baseline tw:gap-2 tw:px-4 tw:pt-4 tw:pb-1.5">
              <h3 id="prj-exp" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.experiments.title') }}</h3>
              <span v-if="experiments.data.value" class="num tw:text-2xs tw:text-ink-3">{{ areaExperiments.length }}</span>
            </div>
            <QueryState :loading="experiments.isLoading.value" :error="experiments.error.value" :empty="!areaExperiments.length" :empty-text="t('projects.experiments.empty')" compact @retry="experiments.refetch()">
              <ExperimentTable :experiments="areaExperiments" :colors="colors" :jobs="jobs.data.value ?? []" @open="(id) => openStudio(id)" />
            </QueryState>
          </section>

          <section class="tw:pb-2" aria-labelledby="prj-runs">
            <div class="tw:flex tw:items-baseline tw:gap-2 tw:px-4 tw:pt-4 tw:pb-1.5">
              <h3 id="prj-runs" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.runs.title') }}</h3>
              <span v-if="runs.data.value" class="num tw:text-2xs tw:text-ink-3">{{ areaRuns.length }}</span>
              <span v-if="invalidRuns" class="tw:text-2xs tw:text-warn">{{ t('projects.runs.invalidCount', { n: invalidRuns }) }}</span>
            </div>
            <QueryState :loading="runs.isLoading.value" :error="runs.error.value" :empty="!areaRuns.length" :empty-text="t('projects.runs.empty')" compact @retry="runs.refetch()">
              <RunTable :runs="areaRuns" :colors="colors" :experiments="experiments.data.value ?? []" @open="openRun" />
            </QueryState>
          </section>
        </template>

        <section class="tw:pb-2" aria-labelledby="prj-migration">
          <div class="tw:flex tw:flex-wrap tw:items-baseline tw:gap-x-2 tw:px-4 tw:pt-4 tw:pb-1.5">
            <h3 id="prj-migration" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.migration.title') }}</h3>
            <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.migration.scope') }}</span>
          </div>
          <MigrationPanel />
        </section>

        <section class="tw:pb-6" aria-labelledby="prj-incomplete">
          <div class="tw:flex tw:flex-wrap tw:items-baseline tw:gap-x-2 tw:px-4 tw:pt-4 tw:pb-1.5">
            <h3 id="prj-incomplete" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.incomplete.title') }}</h3>
            <span v-if="incomplete.data.value" class="num tw:text-2xs tw:text-ink-3">{{ incomplete.data.value.length }}</span>
            <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.incomplete.scope') }}</span>
          </div>
          <QueryState :loading="incomplete.isLoading.value" :error="incomplete.error.value" :empty="!incomplete.data.value?.length" :empty-text="t('projects.incomplete.empty')" compact @retry="incomplete.refetch()">
            <IncompleteRuns :folders="incomplete.data.value ?? []" />
          </QueryState>
        </section>
      </div>
    </WorkspaceLayout>
  </div>
</template>

<style scoped>
/* no Preflight: browsers indent <dd> by default */
dd {
  margin: 0;
}
.tag {
  display: inline-flex;
  align-items: center;
  border-radius: 3px;
  padding: 0 6px;
  font-size: var(--text-2xs, 0.6875rem);
  line-height: 1.125rem;
  color: rgb(var(--v-theme-ink-2));
  border: 1px solid rgb(var(--v-theme-border));
}
.tag--ok {
  color: rgb(var(--v-theme-success));
  border-color: rgb(var(--v-theme-success) / 0.4);
}
.tag--accent {
  color: rgb(var(--v-theme-primary));
  border-color: rgb(var(--v-theme-primary) / 0.45);
}
.desc {
  max-inline-size: 90ch;
  text-align: start;
}
</style>
