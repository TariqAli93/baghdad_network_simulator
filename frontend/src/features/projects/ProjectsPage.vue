<script setup lang="ts">
/**
 * Projects (spec v2.1 §2, screen 1). The list comes from the studio database (GET /api/v1/projects: one project
 * per study area with data, created by the legacy import); while the database holds none, from the configured
 * study areas. Experiments and runs are still read from their own files through the API; the legacy import panel
 * shows the last import's report and runs it again. The project register: New project and "New project with this
 * boundary" open the Study Area's new-area form (projectActions.ts); Import and Export are the .bnsproj archive (A3).
 * Nothing here is computed or restored.
 */
import { CircleCheck, Download, ExternalLink, FolderInput, FolderPlus, GitCompare, MapPinned, Plus, RadioTower } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useListExperiments } from '@/api/generated/experiments/experiments'
import { useListJobs } from '@/api/generated/jobs/jobs'
import type { ExperimentSummary, RunListItem } from '@/api/generated/model'
import { useListProjects } from '@/api/generated/projects/projects'
import { useListIncompleteRuns, useListRuns } from '@/api/generated/runs/runs'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Qty from '@/components/Qty.vue'
import WorkspaceLayout from '@/components/WorkspaceLayout.vue'
import { provideCommands } from '@/composables/commands'
import { useScreenActive } from '@/composables/screen'
import { useShortcuts, type Shortcut } from '@/composables/shortcuts'
import ExperimentTable from '@/features/projects/ExperimentTable.vue'
import { useHistoryActions } from '@/features/projects/history'
import IncompleteRuns from '@/features/projects/IncompleteRuns.vue'
import MigrationPanel from '@/features/projects/MigrationPanel.vue'
import ProcessList from '@/features/projects/ProcessList.vue'
import ProjectArchiveDialog from '@/features/projects/ProjectArchiveDialog.vue'
import { useProjectActions } from '@/features/projects/projectActions'
import ProjectList from '@/features/projects/ProjectList.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { compareReason } from '@/features/projects/reasons'
import ResearchStatus from '@/features/projects/ResearchStatus.vue'
import RunTable from '@/features/projects/RunTable.vue'
import { countsByArea, defaultRow, receiverKm2, roleLabel, rowsFromAreas, rowsWithPending } from '@/features/projects/util'
import NameDialog from '@/features/studio/NameDialog.vue'
import { creationText } from '@/features/study-area/creation'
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
// a study area created since the last data import is listed at once (pending), not only after its first scene build
const rows = computed(() => (fromDatabase.value ? rowsWithPending(projects.data.value ?? [], areaList.value, counts.value) : rowsFromAreas(areaList.value, counts.value)))
const listLoading = computed(() => projects.isLoading.value || (!fromDatabase.value && areas.isLoading.value))
const listError = computed(() => (fromDatabase.value ? null : (areas.error.value ?? null)))
const selectedName = ref<string | null>(null)
// a selection the screen made itself follows the active project when its row arrives later (the database's projects
// load before the configured areas a pending row comes from); a project the user picked stays picked
const pickedByUser = ref(false)
function pick(name: string): void {
  selectedName.value = name
  pickedByUser.value = true
}
watch(
  rows,
  (list) => {
    const gone = !selectedName.value || !list.some((r) => r.key === selectedName.value)
    if (gone) pickedByUser.value = false
    if (gone || !pickedByUser.value) selectedName.value = defaultRow(list, ui.activeProject)?.key ?? null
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

const role = (r: string) => roleLabel(r, t, te)
// an area created in the studio: how it was made, translated from its creation record (the configured description
// stays English as recorded); an area configured by hand: its own description as written
const creation = computed(() => (area.value ? creationText(area.value, t) : null))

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
// ------------------------------------------------------------------ history (legacy History page)
const history = useHistoryActions()
const selectedRuns = ref<string[]>([])
watch(selectedName, () => (selectedRuns.value = []))
type Ask = { kind: 'rename' | 'duplicate'; e: ExperimentSummary } | null
const ask = ref<Ask>(null)
const deleting = ref<ExperimentSummary | null>(null)
async function submitName(name: string): Promise<void> {
  const a = ask.value
  if (!a) return
  const ok = a.kind === 'rename' ? await history.rename(a.e, name) : await history.duplicate(a.e, name)
  if (ok) ask.value = null
}
async function confirmDelete(): Promise<void> {
  if (deleting.value && (await history.remove(deleting.value))) deleting.value = null
}
async function runAgain(e: ExperimentSummary): Promise<void> {
  // as the legacy History: queue the run (with its coverage target), then show the experiment in the Studio
  if ((await history.runAgain(e)) && area.value) history.openStudio(area.value.name, e.experiment_id)
}
function viewRun(r: RunListItem): void {
  if (area.value) history.viewRun(r, area.value.name, experiments.data.value ?? [])
}
function reopenRun(r: RunListItem): void {
  if (area.value) void history.openAsExperiment(r, area.value.name)
}
function openStudyArea(): void {
  if (!area.value) return
  ui.activeProject = area.value.name
  void router.push('/study-area')
}

// ------------------------------------------------------------------ the project register
const register = useProjectActions()
const archive = ref<'export' | 'import' | null>(null)
function sameBoundary(): void {
  if (area.value) register.sameBoundary(area.value, areaList.value.map((a) => a.name))
}

// keyboard and palette (registered while this screen is shown); teleports render only then
const shown = useScreenActive()
const shortcuts: Shortcut[] = [{ keys: '[', run: () => ui.togglePanel('projects', 'left') }]
const commands = () => [
  { id: 'projects-new', label: t('projects.new'), icon: Plus, run: register.newProject },
  { id: 'projects-import', label: t('projects.importTitle'), icon: FolderInput, run: () => (archive.value = 'import') },
  { id: 'projects-set-active', label: t('projects.setActive'), icon: CircleCheck, run: setActive },
  { id: 'projects-open-studio', label: t('projects.openStudio'), icon: RadioTower, run: () => openStudio() },
  { id: 'projects-open-area', label: t('projects.openStudyArea'), icon: MapPinned, run: openStudyArea },
  ...(area.value
    ? [
        { id: 'projects-same-boundary', label: t('projects.duplicate'), icon: FolderPlus, run: sameBoundary },
        { id: 'projects-export', label: t('projects.exportTitle'), icon: Download, run: () => (archive.value = 'export') },
      ]
    : []),
]
useShortcuts(shortcuts)
provideCommands(commands)
</script>

<template>
  <div class="tw:h-full">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="tw:flex tw:min-w-0 tw:flex-1 tw:items-center tw:gap-2">
        <v-btn variant="outlined" :prepend-icon="Plus" class="tw:shrink-0" :title="t('projects.newHint')" data-testid="project-new" @click="register.newProject()">{{ t('projects.new') }}</v-btn>
        <v-btn variant="text" :prepend-icon="FolderInput" class="tw:shrink-0" :title="t('projects.importHint')" data-testid="project-import" @click="archive = 'import'">{{ t('projects.import') }}</v-btn>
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
              <ProjectList :rows="rows" :selected="selectedName" :active="ui.activeProject" @select="pick" />
            </QueryState>
          </div>
          <p class="tw:shrink-0 tw:border-t tw:border-line tw:px-3 tw:py-2 tw:text-2xs tw:text-ink-3">
            {{ fromDatabase ? t('projects.databaseNote') : t('projects.configNote') }}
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
                <template v-if="creation">
                  <p class="desc tw:mt-1.5 tw:text-xs tw:text-ink-2 tw:text-start" data-testid="project-creation">{{ creation.how }}</p>
                  <p v-if="creation.note" class="desc tw:mt-1 tw:text-xs tw:text-ink-2 tw:text-start" dir="auto" data-testid="project-note">{{ creation.note }}</p>
                </template>
                <p v-else class="desc tw:mt-1.5 tw:text-xs tw:text-ink-2 tw:text-start" dir="ltr" lang="en">{{ area.description }}</p>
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
                <v-btn variant="text" :prepend-icon="FolderPlus" :title="t('projects.duplicateHint')" data-testid="project-same-boundary" @click="sameBoundary">{{ t('projects.duplicate') }}</v-btn>
                <v-btn variant="text" :prepend-icon="Download" :title="t('projects.exportHint')" data-testid="project-export" @click="archive = 'export'">{{ t('projects.export') }}</v-btn>
              </div>
            </div>
          </header>

          <section class="tw:pb-2" aria-labelledby="prj-exp">
            <div class="tw:flex tw:items-baseline tw:gap-2 tw:px-4 tw:pt-4 tw:pb-1.5">
              <h3 id="prj-exp" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.experiments.title') }}</h3>
              <span v-if="experiments.data.value" class="num tw:text-2xs tw:text-ink-3">{{ areaExperiments.length }}</span>
            </div>
            <QueryState :loading="experiments.isLoading.value" :error="experiments.error.value" :empty="!areaExperiments.length" :empty-text="t('projects.experiments.empty')" compact @retry="experiments.refetch()">
              <ExperimentTable
                :experiments="areaExperiments"
                :colors="colors"
                :jobs="jobs.data.value ?? []"
                :busy="history.busy.value"
                @open="(id) => openStudio(id)"
                @run-again="runAgain"
                @rename="(e) => (ask = { kind: 'rename', e })"
                @duplicate="(e) => (ask = { kind: 'duplicate', e })"
                @remove="(e) => (deleting = e)"
              />
            </QueryState>
          </section>

          <section class="tw:pb-2" aria-labelledby="prj-runs">
            <div class="tw:flex tw:items-baseline tw:gap-2 tw:px-4 tw:pt-4 tw:pb-1.5">
              <h3 id="prj-runs" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.runs.title') }}</h3>
              <span v-if="runs.data.value" class="num tw:text-2xs tw:text-ink-3">{{ areaRuns.length }}</span>
              <span v-if="invalidRuns" class="tw:text-2xs tw:text-warn">{{ t('projects.runs.invalidCount', { n: invalidRuns }) }}</span>
              <div class="tw:flex-1" />
              <span v-if="selectedRuns.length" class="num tw:text-2xs tw:text-ink-3">{{ t('projects.runs.selected', { n: selectedRuns.length }) }}</span>
              <ExplainedAction :reason="compareReason(selectedRuns.length, t)">
                <v-btn size="x-small" variant="outlined" :prepend-icon="GitCompare" :disabled="selectedRuns.length < 2" :title="t('projects.runs.compareHint')" data-testid="runs-compare" @click="history.compare(selectedRuns)">
                  {{ t('projects.runs.compare', { n: selectedRuns.length }) }}
                </v-btn>
              </ExplainedAction>
            </div>
            <QueryState :loading="runs.isLoading.value" :error="runs.error.value" :empty="!areaRuns.length" :empty-text="t('projects.runs.empty')" compact @retry="runs.refetch()">
              <RunTable v-model:selected="selectedRuns" :runs="areaRuns" :colors="colors" :experiments="experiments.data.value ?? []" :lang="ui.lang" :busy="history.busy.value" @view="viewRun" @reopen="reopenRun" />
            </QueryState>
          </section>
        </template>

        <section class="tw:pb-2" aria-labelledby="prj-processes">
          <div class="tw:flex tw:flex-wrap tw:items-baseline tw:gap-x-2 tw:px-4 tw:pt-4 tw:pb-1.5">
            <h3 id="prj-processes" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.processes.title') }}</h3>
            <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.processes.scope') }}</span>
          </div>
          <ProcessList :jobs="jobs.data.value ?? []" />
        </section>

        <section class="tw:pb-2" aria-labelledby="prj-status">
          <div class="tw:flex tw:flex-wrap tw:items-baseline tw:gap-x-2 tw:px-4 tw:pt-4 tw:pb-1.5">
            <h3 id="prj-status" class="tw:text-xs tw:font-semibold tw:text-ink-2">{{ t('projects.status.title') }}</h3>
            <span class="tw:text-2xs tw:text-ink-3">{{ t('projects.status.scope') }}</span>
          </div>
          <ResearchStatus />
        </section>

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

    <NameDialog
      :open="ask !== null"
      :title="ask?.kind === 'rename' ? t('studio.lifecycle.renameTitle') : t('studio.lifecycle.duplicateTitle')"
      :note="ask?.kind === 'duplicate' ? t('studio.lifecycle.duplicateNote') : ''"
      :initial="ask ? (ask.kind === 'rename' ? ask.e.name : t('studio.lifecycle.copyOf', { name: ask.e.name })) : ''"
      :action="ask?.kind === 'rename' ? t('studio.lifecycle.ok') : t('studio.lifecycle.create')"
      :busy="!!history.busy.value"
      @update:open="(v) => !v && (ask = null)"
      @submit="submitName"
    />
    <v-dialog :model-value="!!deleting" max-width="440" @update:model-value="(v) => !v && (deleting = null)">
      <v-card class="tw:border tw:border-line" data-testid="history-delete-dialog">
        <div class="tw:border-b tw:border-line tw:px-4 tw:py-2.5 tw:text-sm tw:font-semibold">{{ t('studio.lifecycle.deleteTitle') }}</div>
        <v-card-text class="tw:text-xs">{{ t('projects.history.deleteText', { name: deleting?.name ?? '', runs: deleting?.runs ?? 0 }) }}</v-card-text>
        <v-card-actions class="tw:justify-end tw:gap-2 tw:px-4 tw:pb-3">
          <v-btn variant="text" @click="deleting = null">{{ t('common.cancel') }}</v-btn>
          <v-btn color="error" :loading="!!history.busy.value" data-testid="history-delete-confirm" @click="confirmDelete">{{ t('studio.lifecycle.deleteConfirm') }}</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
    <ProjectArchiveDialog :mode="archive" :area="area?.name ?? null" @close="archive = null" />
    <v-snackbar :model-value="!!history.message.value" :color="history.message.value?.error ? 'error' : undefined" data-testid="history-snack" @update:model-value="history.message.value = null">{{ history.message.value?.text }}</v-snackbar>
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
  border-color: rgba(var(--v-theme-success), 0.4);
}
.tag--accent {
  color: rgb(var(--v-theme-primary));
  border-color: rgba(var(--v-theme-primary), 0.45);
}
.desc {
  max-inline-size: 90ch;
  text-align: start;
}
</style>
