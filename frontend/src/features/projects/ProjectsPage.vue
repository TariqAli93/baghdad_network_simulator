<script setup lang="ts">
/**
 * Projects (spec v2.1 §2, screen 1), in Atlas's content layout (Folio): the project register is the index at the
 * reading start, the page is the chosen project — its facts, experiments and runs — or one of the studio-wide pages the
 * index lists under the register (background processes, research status, the legacy import, incomplete run folders;
 * the same for every project). The register comes from the studio database (GET /api/v1/projects: one project per study
 * area with data) with the configured areas it does not hold yet, or from the configured areas before any import.
 * Experiments and runs are read from their own files through the API. The project register's actions: New project and
 * "New project with this boundary" open the Study Area's new-area form (projectActions.ts); Import and Export are the
 * .bnsproj archive (A3). Nothing here is computed or restored.
 */
import {
  Activity,
  CircleCheck,
  DatabaseZap,
  Download,
  ExternalLink,
  FileWarning,
  FolderInput,
  FolderPlus,
  GitCompare,
  MapPinned,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RadioTower,
  ShieldCheck,
  X,
} from '@lucide/vue'
import { computed, ref, watch, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useListExperiments } from '@/api/generated/experiments/experiments'
import { useListJobs } from '@/api/generated/jobs/jobs'
import type { ExperimentSummary, RunListItem } from '@/api/generated/model'
import { useListProjects } from '@/api/generated/projects/projects'
import { useListIncompleteRuns, useListRuns } from '@/api/generated/runs/runs'
import { useListStudyAreas } from '@/api/generated/study-areas/study-areas'
import ExplainedAction from '@/components/ExplainedAction.vue'
import Folio from '@/components/Folio.vue'
import StateBlock from '@/components/StateBlock.vue'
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
import { activeJobs, countsByArea, defaultRow, receiverKm2, roleLabel, rowsFromAreas, rowsWithPending, viewOf, type ProjectsView, type StudioView } from '@/features/projects/util'
import NameDialog from '@/features/studio/NameDialog.vue'
import { creationText } from '@/features/study-area/creation'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

const { t, te } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const router = useRouter()
const route = useRoute()

const FIVE_MIN = { staleTime: 5 * 60_000 }
const areas = useListStudyAreas({ query: FIVE_MIN })
const experiments = useListExperiments({ query: { staleTime: 15_000 } })
const runs = useListRuns({ query: { staleTime: 15_000 } })
const incomplete = useListIncompleteRuns({ query: { staleTime: 60_000 } })
const presentation = useGetPresentation({ query: { staleTime: Infinity } })
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: (q) => (q.state.data?.some((j) => j.execution === 'Running') ? 2000 : 10_000) } })

const projects = useListProjects({ query: { staleTime: 15_000 } })

// ------------------------------------------------------------------ the register (the index)
const areaList = computed(() => areas.data.value ?? [])
const counts = computed(() => countsByArea(areaList.value, experiments.data.value ?? [], runs.data.value ?? []))
// the database's projects once a legacy import created them; the configured study areas before
const fromDatabase = computed(() => (projects.data.value?.length ?? 0) > 0)
// a study area created since the last data import is listed at once (pending), not only after its first scene build
const rows = computed(() => (fromDatabase.value ? rowsWithPending(projects.data.value ?? [], areaList.value, counts.value) : rowsFromAreas(areaList.value, counts.value)))
const listLoading = computed(() => projects.isLoading.value || (!fromDatabase.value && areas.isLoading.value))
const selectedName = ref<string | null>(null)
// a selection the screen made itself follows the active project when its row arrives later (the database's projects
// load before the configured areas a pending row comes from); a project the user picked stays picked
const pickedByUser = ref(false)
watch(
  rows,
  (list) => {
    const gone = !selectedName.value || !list.some((r) => r.key === selectedName.value)
    if (gone) pickedByUser.value = false
    if (gone || !pickedByUser.value) selectedName.value = defaultRow(list, ui.activeProject)?.key ?? null
  },
  { immediate: true },
)
const indexPanel = computed(() => ui.panel('projects', 'left'))

// ------------------------------------------------------------------ what the page shows (?view=)
const view = computed<ProjectsView>(() => viewOf(route.query.view))
function show(v: ProjectsView): void {
  if (v === view.value) return
  const query = { ...route.query }
  if (v === 'project') delete query.view
  else query.view = v
  void router.replace({ query })
}
function pick(name: string): void {
  selectedName.value = name
  pickedByUser.value = true
  show('project')
}
const STUDIO_PAGES: { id: StudioView; icon: Component; title: string; scope: string }[] = [
  { id: 'processes', icon: Activity, title: 'projects.processes.title', scope: 'projects.processes.scope' },
  { id: 'status', icon: ShieldCheck, title: 'projects.status.title', scope: 'projects.status.scope' },
  { id: 'import', icon: DatabaseZap, title: 'projects.migration.title', scope: 'projects.migration.scope' },
  { id: 'incomplete', icon: FileWarning, title: 'projects.incomplete.title', scope: 'projects.incomplete.scope' },
]
const studioPage = computed(() => STUDIO_PAGES.find((p) => p.id === view.value) ?? null)
const liveJobs = computed(() => activeJobs(jobs.data.value ?? []))
function badge(id: StudioView): number | null {
  if (id === 'processes') return liveJobs.value || null
  if (id === 'incomplete') return incomplete.data.value?.length || null
  return null
}

// ------------------------------------------------------------------ the selected project
const selectedRow = computed(() => rows.value.find((r) => r.key === selectedName.value) ?? null)
const area = computed(() => areaList.value.find((a) => a.name === selectedName.value) ?? null)
const areaExperiments = computed(() => (experiments.data.value ?? []).filter((e) => e.area === area.value?.name))
const areaRuns = computed(() => (runs.data.value ?? []).filter((r) => r.area === area.value?.name))
const invalidRuns = computed(() => areaRuns.value.filter((r) => r.invalid).length)
const colors = computed(() => presentation.data.value?.scenario_colors as Record<string, string> | undefined)
const isActive = computed(() => !!area.value && ui.activeProject === area.value.name)
/** what the page says when it shows no project: loading, the server's failure, a database project whose area is not
 * configured here, an empty register (with its next steps), or nothing chosen yet */
const pageState = computed(() => {
  if (area.value) return 'project'
  if (listLoading.value || areas.isLoading.value) return 'loading'
  if (areas.error.value) return 'error'
  if (selectedRow.value) return 'missing'
  return rows.value.length ? 'choose' : 'empty'
})
const role = (r: string | null | undefined) => roleLabel(r, t, te)
// an area created in the studio: how it was made, translated from its creation record (the configured description
// stays English as recorded); an area configured by hand: its own description as written
const creation = computed(() => (area.value ? creationText(area.value, t) : null))
const kicker = computed(() => {
  if (view.value !== 'project') return t('projects.studioWide')
  const a = area.value
  if (!a) return selectedRow.value ? role(selectedRow.value.role) : null
  return `${role(a.role)} · ${a.approved ? t('projects.approved') : t('projects.notApproved')}`
})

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
function openStudyArea(): void {
  if (!area.value) return
  ui.activeProject = area.value.name
  void router.push('/study-area')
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
// a selection names only runs still listed (a run removed by another tab leaves it)
watch(areaRuns, (list) => {
  const ids = new Set(list.map((r) => r.run_id))
  if (selectedRuns.value.some((id) => !ids.has(id))) selectedRuns.value = selectedRuns.value.filter((id) => ids.has(id))
})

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
  ...STUDIO_PAGES.map((p) => ({ id: `projects-view-${p.id}`, label: t(p.title), icon: p.icon, run: () => show(p.id) })),
]
useShortcuts(shortcuts)
provideCommands(commands)
</script>

<template>
  <div class="prj">
    <Teleport v-if="shown" to="#screen-toolbar" defer>
      <div class="prj__tools">
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :title="t('projects.newHint')" data-testid="project-new" @click="register.newProject()">
          <Plus :size="15" aria-hidden="true" />{{ t('projects.new') }}
        </button>
        <button type="button" class="at-tool" :title="t('projects.importHint')" data-testid="project-import" @click="archive = 'import'">
          <FolderInput :size="15" aria-hidden="true" />{{ t('projects.import') }}
        </button>
      </div>
    </Teleport>

    <Teleport v-if="shown" to="#status-slot" defer>
      <span>{{ t('projects.count', { n: rows.length }) }}</span>
    </Teleport>

    <Folio :title="view === 'project' ? (area?.name ?? selectedRow?.name ?? null) : studioPage ? t(studioPage.title) : null" :kicker="kicker" :index="280" :measure="view === 'project' ? 1480 : 1040" testid="projects-folio">
      <template v-if="!indexPanel.collapsed" #index>
        <div class="ix">
          <div class="ix__head">
            <h2 class="ix__title">{{ t('nav.projects') }}</h2>
            <span class="ix__count num">{{ rows.length }}</span>
            <button type="button" class="at-icon at-icon--sm" :aria-label="t('shell.sheet.collapse', { name: t('nav.projects') })" :title="`${t('shell.sheet.collapse', { name: t('nav.projects') })} ([)`" @click="indexPanel.collapsed = true">
              <PanelLeftClose :size="16" class="ix__flip" />
            </button>
          </div>
          <div class="ix__list">
            <!-- loading here; a failure or an empty register is the page's state (said once, with its next step) -->
            <QueryState v-if="listLoading" :loading="true" :error="null" compact />
            <ProjectList v-else-if="rows.length" :rows="rows" :selected="view === 'project' ? selectedName : null" :active="ui.activeProject" @select="pick" />
            <p class="ix__note">{{ fromDatabase ? t('projects.databaseNote') : t('projects.configNote') }}</p>
          </div>
          <nav class="ix__studio" :aria-label="t('projects.studioWide')">
            <p class="ix__eyebrow">{{ t('projects.studioWide') }}</p>
            <button
              v-for="p in STUDIO_PAGES"
              :key="p.id"
              type="button"
              class="ix__page"
              :aria-current="view === p.id ? 'page' : undefined"
              :data-testid="`projects-view-${p.id}`"
              @click="show(p.id)"
            >
              <component :is="p.icon" :size="16" aria-hidden="true" />
              <span class="ix__label">{{ t(p.title) }}</span>
              <span v-if="badge(p.id)" class="at-tag" :class="p.id === 'processes' ? 'at-tag--info' : 'at-tag--warn'">{{ badge(p.id) }}</span>
            </button>
          </nav>
        </div>
      </template>

      <template #head>
        <div class="ph">
          <button v-if="indexPanel.collapsed" type="button" class="at-icon at-icon--sm ph__unfold" :aria-label="t('shell.sheet.reopen', { name: t('nav.projects') })" :title="`${t('shell.sheet.reopen', { name: t('nav.projects') })} ([)`" @click="indexPanel.collapsed = false">
            <PanelLeftOpen :size="16" class="ix__flip" />
          </button>
          <template v-if="view !== 'project' && studioPage">
            <h2 class="ph__title">{{ t(studioPage.title) }}</h2>
            <p class="ph__desc">{{ t(studioPage.scope) }}</p>
          </template>
          <template v-else-if="selectedRow">
            <h2 class="ph__title">
              <bdi dir="ltr">{{ area?.name ?? selectedRow.name }}</bdi>
              <span v-if="isActive" class="at-tag at-tag--ok">{{ t('projects.isActive') }}</span>
            </h2>
            <template v-if="area">
              <template v-if="creation">
                <p class="ph__desc" data-testid="project-creation">{{ creation.how }}</p>
                <p v-if="creation.note" class="ph__desc" dir="auto" data-testid="project-note">{{ creation.note }}</p>
              </template>
              <p v-else-if="area.description" class="ph__desc ph__desc--en" dir="ltr" lang="en">{{ area.description }}</p>
              <div class="ph__acts">
                <button type="button" class="at-btn at-btn--primary at-btn--sm" @click="openStudio()"><ExternalLink :size="15" aria-hidden="true" />{{ t('projects.openStudio') }}</button>
                <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="openStudyArea"><MapPinned :size="15" aria-hidden="true" />{{ t('projects.openStudyArea') }}</button>
                <button v-if="!isActive" type="button" class="at-btn at-btn--secondary at-btn--sm" @click="setActive"><CircleCheck :size="15" aria-hidden="true" />{{ t('projects.setActive') }}</button>
                <span class="ph__sep" aria-hidden="true" />
                <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('projects.duplicateHint')" data-testid="project-same-boundary" @click="sameBoundary">
                  <FolderPlus :size="15" aria-hidden="true" />{{ t('projects.duplicate') }}
                </button>
                <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('projects.exportHint')" data-testid="project-export" @click="archive = 'export'">
                  <Download :size="15" aria-hidden="true" />{{ t('projects.export') }}
                </button>
              </div>
            </template>
          </template>
          <h2 v-else class="ph__title ph__title--quiet">{{ t('nav.projects') }}</h2>
        </div>
      </template>

      <!-- studio-wide pages -->
      <ProcessList v-if="view === 'processes'" :jobs="jobs.data.value ?? []" />
      <ResearchStatus v-else-if="view === 'status'" />
      <MigrationPanel v-else-if="view === 'import'" />
      <QueryState v-else-if="view === 'incomplete'" :loading="incomplete.isLoading.value" :error="incomplete.error.value" :empty="!incomplete.data.value?.length" :empty-text="t('projects.incomplete.empty')" @retry="incomplete.refetch()">
        <IncompleteRuns :folders="incomplete.data.value ?? []" />
      </QueryState>

      <!-- the project -->
      <template v-else>
        <QueryState v-if="pageState === 'loading' || pageState === 'error'" :loading="pageState === 'loading'" :error="areas.error.value" @retry="areas.refetch()" />
        <StateBlock v-else-if="pageState === 'missing'" kind="blocked" :title="t('projects.reasons.areaMissing')" :text="t('projects.areaNotConfigured')" />
        <StateBlock v-else-if="pageState === 'empty'" kind="empty" :title="t('projects.noProjectsTitle')" :text="t('projects.noProjectsText')">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" @click="register.newProject()"><Plus :size="15" aria-hidden="true" />{{ t('projects.new') }}</button>
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="archive = 'import'"><FolderInput :size="15" aria-hidden="true" />{{ t('projects.import') }}</button>
        </StateBlock>
        <StateBlock v-else-if="pageState === 'choose'" kind="empty" :title="t('projects.chooseProject')" plain />
        <template v-else-if="area">
          <dl class="facts" :aria-label="t('projects.factsTitle')">
            <div>
              <dt>{{ t('projects.facts.receiver') }}</dt>
              <dd>
                <bdi dir="ltr" class="facts__big num">{{ receiverKm2(area)?.toFixed(2) ?? '—' }} <span class="facts__unit">km²</span></bdi>
                <bdi dir="ltr" class="facts__sub num">{{ area.receiver_area_m.join(' × ') }} m</bdi>
              </dd>
            </div>
            <div>
              <dt>{{ t('projects.facts.margin') }}</dt>
              <dd><bdi dir="ltr" class="facts__big num">{{ area.margin_m }} <span class="facts__unit">m</span></bdi></dd>
            </div>
            <div>
              <dt>{{ t('projects.facts.centre') }}</dt>
              <dd><bdi dir="ltr" class="num">{{ area.center_lat.toFixed(4) }}°N {{ area.center_lon.toFixed(4) }}°E</bdi></dd>
            </div>
            <div>
              <dt>{{ t('projects.facts.snapshot') }}</dt>
              <dd><bdi dir="ltr" class="facts__id">{{ area.snapshot }}</bdi></dd>
            </div>
            <div class="facts__wide">
              <dt>{{ t('projects.facts.primaryVariant') }}</dt>
              <dd>
                <bdi dir="ltr" class="facts__id" :title="area.variants.join('\n')">{{ area.primary_variant ?? '—' }}</bdi>
                <span class="facts__sub">{{ t('projects.variantsCount', { n: area.variants.length }) }}</span>
              </dd>
            </div>
          </dl>
          <p v-if="!area.research_dataset" class="at-callout at-callout--warn prj__dev">{{ t('projects.developmentData') }}</p>

          <section class="sec" aria-labelledby="prj-exp">
            <div class="sec__head">
              <h3 id="prj-exp" class="sec__title">{{ t('projects.experiments.title') }}</h3>
              <span v-if="experiments.data.value" class="sec__count num">{{ areaExperiments.length }}</span>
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

          <section class="sec" aria-labelledby="prj-runs">
            <div class="sec__head">
              <h3 id="prj-runs" class="sec__title">{{ t('projects.runs.title') }}</h3>
              <span v-if="runs.data.value" class="sec__count num">{{ areaRuns.length }}</span>
              <span v-if="invalidRuns" class="at-tag at-tag--warn">{{ t('projects.runs.invalidCount', { n: invalidRuns }) }}</span>
              <span class="sec__fill" />
              <template v-if="selectedRuns.length">
                <span class="sec__sel num" aria-live="polite">{{ t('projects.runs.selected', { n: selectedRuns.length }) }}</span>
                <button type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="runs-clear" @click="selectedRuns = []"><X :size="14" aria-hidden="true" />{{ t('projects.runs.clear') }}</button>
              </template>
              <ExplainedAction :reason="compareReason(selectedRuns.length, t)">
                <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="selectedRuns.length < 2" :title="selectedRuns.length < 2 ? undefined : t('projects.runs.compareHint')" data-testid="runs-compare" @click="history.compare(selectedRuns)">
                  <GitCompare :size="15" aria-hidden="true" />{{ t('projects.runs.compare', { n: selectedRuns.length }) }}
                </button>
              </ExplainedAction>
            </div>
            <QueryState :loading="runs.isLoading.value" :error="runs.error.value" :empty="!areaRuns.length" :empty-text="t('projects.runs.empty')" compact @retry="runs.refetch()">
              <RunTable v-model:selected="selectedRuns" :runs="areaRuns" :colors="colors" :experiments="experiments.data.value ?? []" :lang="ui.lang" :busy="history.busy.value" @view="viewRun" @reopen="reopenRun" />
            </QueryState>
          </section>
        </template>
      </template>
    </Folio>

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
    <v-dialog :model-value="!!deleting" max-width="460" :aria-label="t('studio.lifecycle.deleteTitle')" @update:model-value="(v) => !v && (deleting = null)">
      <div class="at-dialog" data-testid="history-delete-dialog">
        <div class="at-dialog__head"><h2 class="at-dialog__title">{{ t('studio.lifecycle.deleteTitle') }}</h2></div>
        <p class="at-dialog__text">{{ t('projects.history.deleteText', { name: deleting?.name ?? '', runs: deleting?.runs ?? 0 }) }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="deleting = null">{{ t('common.cancel') }}</button>
          <button type="button" class="at-btn at-btn--danger" :disabled="!!history.busy.value" :aria-busy="!!history.busy.value" data-testid="history-delete-confirm" @click="confirmDelete">
            {{ t('studio.lifecycle.deleteConfirm') }}
          </button>
        </div>
      </div>
    </v-dialog>
    <ProjectArchiveDialog :mode="archive" :area="area?.name ?? null" @close="archive = null" />
    <v-snackbar :model-value="!!history.message.value" :color="history.message.value?.error ? 'error' : undefined" data-testid="history-snack" @update:model-value="history.message.value = null">{{ history.message.value?.text }}</v-snackbar>
  </div>
</template>

<style scoped>
.prj {
  block-size: 100%;
  min-block-size: 0;
}
.prj__tools {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 6px;
  min-inline-size: 0;
}

/* ---------------------------------------------------------------- the index: the register, then the studio pages */
.ix {
  display: flex;
  flex-direction: column;
  min-block-size: 100%;
}
.ix__head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-block: 14px 8px;
  padding-inline: 20px 10px;
}
.ix__title {
  font-size: 1rem;
  font-weight: 600;
}
.ix__count {
  flex: 1;
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
/* the panel glyphs point to the reading start */
[dir='rtl'] .ix__flip {
  scale: -1 1;
}
.ix__list {
  flex: 1;
}
.ix__note {
  padding: 4px 20px 16px;
  font-size: 0.75rem;
  line-height: 1.45;
  color: rgb(var(--v-theme-ink-3));
  text-wrap: pretty;
}
html[lang='ar'] .ix__note {
  line-height: 1.6;
}
.ix__studio {
  display: grid;
  gap: 2px;
  padding: 12px 8px 12px;
  border-block-start: 1px solid rgb(var(--v-theme-border));
  background: rgb(var(--v-theme-surface-variant));
}
.ix__eyebrow {
  padding: 2px 12px 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.ix__page {
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 36px;
  padding-inline: 12px 8px;
  border-radius: 8px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  transition: background-color 120ms ease-out, color 120ms ease-out;
}
.ix__page:hover {
  color: rgb(var(--v-theme-ink));
  background: rgba(var(--v-theme-ink), 0.06);
}
.ix__page[aria-current='page'] {
  color: rgb(var(--v-theme-on-primary));
  background: rgb(var(--v-theme-primary));
  font-weight: 600;
}
.ix__page[aria-current='page'] .at-tag {
  box-shadow: none;
}
.ix__label {
  flex: 1;
  min-inline-size: 0;
}

/* ---------------------------------------------------------------- the page head */
.ph {
  display: grid;
  gap: 6px;
  min-inline-size: 0;
}
.ph__unfold {
  justify-self: start;
  margin-inline-start: -6px;
}
.ph__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  font-size: 1.25rem;
  line-height: 1.3;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.ph__title--quiet {
  color: rgb(var(--v-theme-ink-3));
}
.ph__desc {
  max-inline-size: 80ch;
  font-size: 0.875rem;
  line-height: 1.5;
  color: rgb(var(--v-theme-ink-2));
  text-align: start;
  text-wrap: pretty;
}
html[lang='ar'] .ph__desc:not(.ph__desc--en) {
  line-height: 1.6;
}
.ph__desc--en {
  font-size: 0.8125rem;
}
.ph__acts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-block-start: 8px;
}
.ph__sep {
  inline-size: 1px;
  block-size: 20px;
  margin-inline: 4px;
  background: rgb(var(--v-theme-border-strong));
}

/* ---------------------------------------------------------------- the project's facts (a margin note of the atlas page) */
.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10.5rem, 1fr));
  margin: 0 0 8px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.facts > div {
  display: grid;
  align-content: start;
  gap: 4px;
  padding-block: 4px 14px;
  padding-inline-end: 16px;
  min-inline-size: 0;
}
.facts__wide {
  grid-column: span 2;
}
.facts dt {
  font-size: 0.75rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.facts dd {
  display: grid;
  gap: 2px;
  margin: 0;
  min-inline-size: 0;
  font-size: 0.875rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink));
}
/* left-to-right runs sit at the reading start of their cell, not stretched across it */
.facts dd > * {
  justify-self: start;
}
.facts__big {
  font-family: var(--font-display);
  font-size: 1.375rem;
  line-height: 1.15;
  font-weight: 600;
  justify-self: start;
}
.facts__unit {
  font-family: inherit;
  font-size: 0.8125rem;
  font-weight: 500;
  color: rgb(var(--v-theme-ink-3));
}
.facts__sub {
  font-size: 0.75rem;
  font-weight: 400;
  color: rgb(var(--v-theme-ink-3));
  justify-self: start;
}
.facts__id {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  justify-self: start;
  max-inline-size: 100%;
}
.prj__dev {
  margin-block: 12px 4px;
}

/* ---------------------------------------------------------------- sections */
.sec {
  display: grid;
  gap: 6px;
  padding-block-start: 22px;
}
.sec__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-block-size: 32px;
}
.sec__title {
  font-size: 1rem;
  font-weight: 600;
}
.sec__count {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-3));
}
.sec__fill {
  flex: 1;
}
.sec__sel {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
</style>
