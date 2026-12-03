<script setup lang="ts">
/**
 * Projects (project-driven Task 04): the entry point of Atlas, in its content layout (Folio). The index is the
 * register of the studio database's projects (search, order) above the studio-wide pages (background processes,
 * research status, the legacy import, incomplete run folders); the page is the chosen project: its status, study
 * areas, experiments, runs and recent activity, with Open / Close / Edit.
 *
 * A project needs only a name (New project). Opening a project makes it the context of every other screen
 * (ui.projectId, features/projects/session.ts); nothing is ever chosen for the user: no default project, no default
 * study area. Experiments and runs are read from their own files through the API, filtered to the project's areas.
 */
import {
  Activity,
  CircleCheck,
  DatabaseZap,
  Download,
  Archive,
  ArchiveRestore,
  Copy,
  ExternalLink,
  FileWarning,
  FolderInput,
  FolderOpen,
  GitCompare,
  MapPinned,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Plus,
  RadioTower,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from '@lucide/vue'
import { keepPreviousData } from '@tanstack/vue-query'
import { useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch, type Component } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import { useListExperiments } from '@/api/generated/experiments/experiments'
import { useListJobs } from '@/api/generated/jobs/jobs'
import type { ExperimentSummary, ProjectTrashPurgeIn, RunListItem } from '@/api/generated/model'
import { archiveProject, createProject, deleteProject, duplicateProject, editProject, purgeTrash, restoreProject, trashProject, useGetProject, useGetProjectActivity, useListProjects } from '@/api/generated/projects/projects'
import Segmented from '@/components/Segmented.vue'
import { useListIncompleteRuns, useListRuns } from '@/api/generated/runs/runs'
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
import ProjectFormDialog from '@/features/projects/ProjectFormDialog.vue'
import ProjectList from '@/features/projects/ProjectList.vue'
import ProjectRemoveDialog from '@/features/projects/ProjectRemoveDialog.vue'
import ProjectTrashPurgeDialog from '@/features/projects/ProjectTrashPurgeDialog.vue'
import QueryState from '@/features/projects/QueryState.vue'
import { compareReason } from '@/features/projects/reasons'
import ResearchStatus from '@/features/projects/ResearchStatus.vue'
import RunTable from '@/features/projects/RunTable.vue'
import { ofProject, ofScope, scopeNames } from '@/features/projects/scope'
import { useProjectSession } from '@/features/projects/session'
import { activeJobs, errorInfo, roleLabel, rowsFromProjects, viewOf, type ProjectsView, type StudioView } from '@/features/projects/util'
import NameDialog from '@/features/studio/NameDialog.vue'
import { stamp } from '@/lib/format'
import { useStudioStore } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

const { t, te } = useI18n()
const ui = useUiStore()
const studio = useStudioStore()
const router = useRouter()
const route = useRoute()
const qc = useQueryClient()
const session = useProjectSession()

const experiments = useListExperiments({ query: { staleTime: 15_000 } })
const runs = useListRuns({ query: { staleTime: 15_000 } })
const incomplete = useListIncompleteRuns({ query: { staleTime: 60_000 } })
const presentation = useGetPresentation({ query: { staleTime: Infinity } })
const jobs = useListJobs({ limit: 20 }, { query: { refetchInterval: (q) => (q.state.data?.some((j) => j.execution === 'Running') ? 2000 : 10_000) } })

// ------------------------------------------------------------------ the register (the index): search and order
type Sort = 'recent' | 'created' | 'name'
const search = ref('')
const sort = ref<Sort>('recent')
// the register shows the active projects, the archive or the trash (Task 05)
type ListState = 'active' | 'archived' | 'trash'
const listState = ref<ListState>('active')
const params = computed(() => ({ q: search.value.trim() || undefined, sort: sort.value, state: listState.value }))
const projects = useListProjects(params, { query: { staleTime: 15_000, placeholderData: keepPreviousData } })
const rows = computed(() => rowsFromProjects(projects.data.value ?? []))
const searching = computed(() => !!search.value.trim())
/** no project at all (not a search without a match): the first-launch state */
const firstLaunch = computed(() => !searching.value && listState.value === 'active' && projects.isSuccess.value && !rows.value.length)
// the page shows the project the user chose in the register, else the open one; never a default
const selectedId = ref<string | null>(ui.projectId)
watch(
  () => ui.projectId,
  (id) => {
    if (id && !selectedId.value) selectedId.value = id
  },
)
const indexPanel = computed(() => ui.panel('projects', 'left'))

// ------------------------------------------------------------------ what the page shows (?view=)
const view = computed<ProjectsView>(() => viewOf(route.query.view))
function show(v: ProjectsView): void {
  if (v === view.value) return
  const query = { ...route.query }
  delete query.needProject
  if (v === 'project') delete query.view
  else query.view = v
  void router.replace({ query })
}
function pick(id: string): void {
  selectedId.value = id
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
const needProject = computed(() => route.query.needProject === '1' && !ui.projectId)

// ------------------------------------------------------------------ the chosen project
const detailId = computed(() => selectedId.value ?? '')
const detail = useGetProject(detailId, { query: { enabled: computed(() => !!selectedId.value), retry: false, staleTime: 15_000 } })
const project = computed(() => (selectedId.value && detail.data.value?.id === selectedId.value ? detail.data.value : null))
const activity = useGetProjectActivity(detailId, { limit: 12 }, { query: { enabled: computed(() => !!selectedId.value), staleTime: 15_000 } })
const names = computed(() => scopeNames(project.value))
const projectExperiments = computed(() => ofProject(experiments.data.value, names.value, project.value?.id ?? null))
const projectRuns = computed(() => ofScope(runs.data.value, names.value))
// a duplicated project shows the source's runs of the shared areas: referenced, not copied (marked in the table)
const referencedRuns = computed(() => {
  const p = project.value
  if (!p?.duplicated_from) return new Set<string>()
  const own = new Set(p.runs.map((r) => r.run_key))
  return new Set(projectRuns.value.filter((r) => !own.has(r.run_id)).map((r) => r.run_id))
})
const readOnly = computed(() => !!project.value && project.value.lifecycle !== 'active')
const invalidRuns = computed(() => projectRuns.value.filter((r) => r.invalid).length)
const colors = computed(() => presentation.data.value?.scenario_colors as Record<string, string> | undefined)
const isOpen = computed(() => !!project.value && ui.projectId === project.value.id)
const pageState = computed(() => {
  if (project.value) return 'project'
  if (selectedId.value && detail.isLoading.value) return 'loading'
  if (selectedId.value && detail.error.value) return 'error'
  if (projects.isLoading.value) return 'loading'
  if (projects.error.value) return 'listError'
  if (firstLaunch.value) return 'empty'
  return 'choose'
})
const role = (r: string | null | undefined) => roleLabel(r, t, te)
const kicker = computed(() => {
  if (view.value !== 'project') return t('projects.studioWide')
  return project.value ? t(`projects.statusLabel.${project.value.status}`) : null
})

// ------------------------------------------------------------------ opening, switching, closing
const switching = ref<{ id: string; then?: () => void } | null>(null)
const opening = ref(false)
async function open(id: string, then?: () => void): Promise<void> {
  if (ui.projectId && ui.projectId !== id && session.hasUnsavedEdits() && !switching.value) {
    switching.value = { id, then }
    return
  }
  switching.value = null
  opening.value = true
  try {
    await session.open(id)
    then?.()
  } catch (e) {
    history.message.value = { text: errorInfo(e).message, error: true }
  } finally {
    opening.value = false
  }
}
function closeProject(): void {
  session.close()
}
/** an action on the chosen project's content: the project is opened first (its context), then the action runs */
function inProject(action: () => void): void {
  const p = project.value
  if (!p) return
  if (isOpen.value) action()
  else void open(p.id, action)
}
function openStudio(experimentId?: string, runId?: string | null): void {
  inProject(() => {
    if (experimentId) {
      studio.experimentId = experimentId
      studio.runId = runId ?? null
    }
    void router.push('/studio')
  })
}
function openStudyArea(area?: string): void {
  inProject(() => {
    if (area) ui.activeArea = area
    void router.push('/study-area')
  })
}

// ------------------------------------------------------------------ create and edit
const form = ref<'create' | 'edit' | null>(null)
const formBusy = ref(false)
const formError = ref<string | null>(null)
watch(form, () => (formError.value = null))
async function submitForm(value: { name: string; description: string }): Promise<void> {
  formBusy.value = true
  formError.value = null
  try {
    if (form.value === 'create') {
      const created = await createProject({ name: value.name, description: value.description })
      search.value = ''
      await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })
      selectedId.value = created.id
      show('project')
      await open(created.id)
    } else if (form.value === 'edit' && project.value) {
      await editProject(project.value.id, { revision: project.value.revision, name: value.name, description: value.description })
      await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })
    }
    form.value = null
  } catch (e) {
    const info = errorInfo(e)
    formError.value = info.code && te(`projects.form.errors.${info.code}`) ? t(`projects.form.errors.${info.code}`) : info.message
  } finally {
    formBusy.value = false
  }
}

// ------------------------------------------------------------------ lifecycle: archive, restore, duplicate, trash, delete
const removing = ref<'trash' | 'purge' | null>(null)
const lifeBusy = ref(false)
const lifeError = ref<string | null>(null)
const duplicating = ref(false)
const emptyTrashOpen = ref(false)
const bulkPurgeBusy = ref(false)
const bulkPurgeError = ref<string | null>(null)
watch(removing, () => (lifeError.value = null))
watch(emptyTrashOpen, () => (bulkPurgeError.value = null))
function removeFromRegister(id: string): void {
  selectedId.value = id
  removing.value = listState.value === 'trash' ? 'purge' : 'trash'
}
function openEmptyTrash(): void {
  bulkPurgeError.value = null
  emptyTrashOpen.value = true
}
function lifecycleError(e: unknown): string {
  const info = errorInfo(e)
  return info.code && te(`projects.lifecycle.errors.${info.code}`) ? t(`projects.lifecycle.errors.${info.code}`) : info.message
}
async function refreshProjects(): Promise<void> {
  await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects'] })
  // the page's own project is read again explicitly: closing the open project moves the shell's query off it, and the
  // page must show the new state (archived, in the trash) at once
  if (selectedId.value) await Promise.all([detail.refetch(), activity.refetch()])
}
async function lifecycleAction(action: 'archive' | 'restore', id: string): Promise<void> {
  lifeBusy.value = true
  try {
    if (action === 'archive') {
      await archiveProject(id)
      if (ui.projectId === id) session.close()               // an archived project is read-only
      history.message.value = { text: t('projects.lifecycle.archived') }
    } else {
      await restoreProject(id)
      history.message.value = { text: t('projects.lifecycle.restored') }
    }
    await refreshProjects()
  } catch (e) {
    history.message.value = { text: lifecycleError(e), error: true }
  } finally {
    lifeBusy.value = false
  }
}
async function confirmRemove(typed: string): Promise<void> {
  const p = project.value
  if (!p || !removing.value) return
  lifeBusy.value = true
  lifeError.value = null
  try {
    if (removing.value === 'trash') {
      await trashProject(p.id)
      if (ui.projectId === p.id) session.close()
      history.message.value = { text: t('projects.lifecycle.trashed') }
    } else {
      await deleteProject(p.id, { confirm: typed })
      selectedId.value = null
      history.message.value = { text: t('projects.lifecycle.purged') }
    }
    removing.value = null
    await refreshProjects()
  } catch (e) {
    lifeError.value = lifecycleError(e)
  } finally {
    lifeBusy.value = false
  }
}
async function confirmEmptyTrash(body: ProjectTrashPurgeIn): Promise<void> {
  bulkPurgeBusy.value = true
  bulkPurgeError.value = null
  try {
    await purgeTrash(body)
    const purgedIds = new Set(body.project_ids)
    if (ui.projectId && purgedIds.has(ui.projectId)) session.close()
    if (selectedId.value && purgedIds.has(selectedId.value)) selectedId.value = null
    emptyTrashOpen.value = false
    await refreshProjects()
    history.message.value = {
      text: t('projects.lifecycle.emptyTrashComplete', { count: body.project_ids.length }),
    }
  } catch (e) {
    bulkPurgeError.value = lifecycleError(e)
    await qc.invalidateQueries({ queryKey: ['api', 'v1', 'projects', 'trash', 'purge'] })
  } finally {
    bulkPurgeBusy.value = false
  }
}
async function submitDuplicate(name: string): Promise<void> {
  const p = project.value
  if (!p) return
  lifeBusy.value = true
  try {
    const out = await duplicateProject(p.id, { name })
    duplicating.value = false
    listState.value = 'active'
    await refreshProjects()
    selectedId.value = out.project.id
    history.message.value = { text: t('projects.lifecycle.duplicated', { experiments: out.copied.experiments?.length ?? 0, runs: out.referenced.runs ?? 0 }) }
  } catch (e) {
    history.message.value = { text: lifecycleError(e), error: true }
  } finally {
    lifeBusy.value = false
  }
}

// ------------------------------------------------------------------ history (experiments and runs of the project)
const history = useHistoryActions()
const selectedRuns = ref<string[]>([])
watch(selectedId, () => (selectedRuns.value = []))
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
function runAgain(e: ExperimentSummary): void {
  inProject(async () => {
    if ((await history.runAgain(e)) && e.area) history.openStudio(e.area, e.experiment_id)
  })
}
function viewRun(r: RunListItem): void {
  inProject(() => r.area && history.viewRun(r, r.area, projectExperiments.value))
}
function reopenRun(r: RunListItem): void {
  inProject(() => r.area && void history.openAsExperiment(r, r.area))
}
watch(projectRuns, (list) => {
  const ids = new Set(list.map((r) => r.run_id))
  if (selectedRuns.value.some((id) => !ids.has(id))) selectedRuns.value = selectedRuns.value.filter((id) => ids.has(id))
})
const archive = ref<'export' | 'import' | null>(null)
const exportArea = ref<string | null>(null)
const exportProjectId = ref<string | null>(null)
function exportOf(area: string, projectId: string): void {
  exportProjectId.value = projectId
  exportArea.value = area
  archive.value = 'export'
}

// keyboard and palette (registered while this screen is shown); teleports render only then
const shown = useScreenActive()
const shortcuts: Shortcut[] = [{ keys: '[', run: () => ui.togglePanel('projects', 'left') }]
const commands = () => [
  { id: 'projects-new', label: t('projects.new'), icon: Plus, run: () => (form.value = 'create') },
  { id: 'projects-import', label: t('projects.importTitle'), icon: FolderInput, run: () => (archive.value = 'import') },
  ...(project.value && !isOpen.value ? [{ id: 'projects-open', label: t('projects.open'), icon: CircleCheck, run: () => void open(project.value!.id) }] : []),
  ...(project.value
    ? [
        { id: 'projects-edit', label: t('projects.form.editTitle'), icon: Pencil, run: () => (form.value = 'edit') },
        { id: 'projects-open-studio', label: t('projects.openStudio'), icon: RadioTower, run: () => openStudio() },
        { id: 'projects-open-area', label: t('projects.openStudyArea'), icon: MapPinned, run: () => openStudyArea() },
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
        <button type="button" class="at-btn at-btn--secondary at-btn--sm" :title="t('projects.newHint')" data-testid="project-new" @click="form = 'create'">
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

    <Folio :title="view === 'project' ? (project?.name ?? null) : studioPage ? t(studioPage.title) : null" :kicker="kicker" :index="280" :measure="view === 'project' ? 1480 : 1040" testid="projects-folio">
      <template v-if="!indexPanel.collapsed" #index>
        <div class="ix">
          <div class="ix__head">
            <h2 class="ix__title">{{ t('nav.projects') }}</h2>
            <span class="ix__count num">{{ rows.length }}</span>
            <button type="button" class="at-icon at-icon--sm" :aria-label="t('shell.sheet.collapse', { name: t('nav.projects') })" :title="`${t('shell.sheet.collapse', { name: t('nav.projects') })} ([)`" @click="indexPanel.collapsed = true">
              <PanelLeftClose :size="16" class="ix__flip" />
            </button>
          </div>
          <div class="ix__find">
            <label class="ix__search">
              <Search :size="14" aria-hidden="true" class="ix__search-icon" />
              <span class="tw:sr-only">{{ t('projects.search.label') }}</span>
              <input v-model="search" type="search" dir="auto" :placeholder="t('projects.search.placeholder')" data-testid="project-search" />
            </label>
            <select v-model="sort" class="ix__sort" :aria-label="t('projects.search.order')" data-testid="project-sort">
              <option value="recent">{{ t('projects.search.recent') }}</option>
              <option value="created">{{ t('projects.search.created') }}</option>
              <option value="name">{{ t('projects.search.name') }}</option>
            </select>
          </div>
          <div class="ix__states">
            <Segmented v-model="listState" :options="[{ value: 'active', label: t('projects.lifecycle.listActive') }, { value: 'archived', label: t('projects.lifecycle.listArchived') }, { value: 'trash', label: t('projects.lifecycle.listTrash') }]" :label="t('projects.lifecycle.listLabel')" size="sm" block testid="project-states" />
          </div>
          <div class="ix__list">
            <QueryState v-if="projects.isLoading.value" :loading="true" :error="null" compact />
            <ProjectList v-else-if="rows.length || listState === 'trash'" :rows="rows" :selected="view === 'project' ? selectedId : null" :active="ui.projectId" :state="listState" @select="pick" @remove="removeFromRegister" @empty-trash="openEmptyTrash" />
            <p v-if="!projects.isLoading.value && !rows.length && searching" class="ix__note" data-testid="project-no-match">{{ t('projects.search.none', { q: search.trim() }) }}</p>
            <p v-else-if="!projects.isLoading.value && !rows.length && listState !== 'active'" class="ix__note" data-testid="project-state-empty">{{ t(`projects.lifecycle.empty.${listState}`) }}</p>
            <p v-if="rows.length" class="ix__note">{{ t('projects.registerNote') }}</p>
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
          <p v-if="needProject" class="at-callout at-callout--info" role="status" data-testid="project-needed">{{ t('projects.needProject') }}</p>
          <template v-if="view !== 'project' && studioPage">
            <h2 class="ph__title">{{ t(studioPage.title) }}</h2>
            <p class="ph__desc">{{ t(studioPage.scope) }}</p>
          </template>
          <template v-else-if="project">
            <h2 class="ph__title">
              <bdi dir="auto" data-testid="project-title">{{ project.name }}</bdi>
              <span v-if="isOpen" class="at-tag at-tag--ok" data-testid="project-open-tag">{{ t('projects.isOpen') }}</span>
            </h2>
            <p v-if="project.description" class="ph__desc" dir="auto" data-testid="project-description">{{ project.description }}</p>
            <p v-else class="ph__desc ph__desc--quiet">{{ t('projects.noDescription') }}</p>
            <p v-if="project.duplicated_from" class="ph__desc ph__desc--quiet" data-testid="project-duplicated">{{ t('projects.lifecycle.duplicateOf') }}</p>
            <div v-if="readOnly" class="at-callout at-callout--warn" role="status" data-testid="project-readonly">
              {{ project.lifecycle === 'trash' ? t('projects.lifecycle.inTrash') : t('projects.lifecycle.inArchive') }}
            </div>
            <div v-if="readOnly" class="ph__acts">
              <button type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="lifeBusy" data-testid="project-restore" @click="lifecycleAction('restore', project.id)"><ArchiveRestore :size="15" aria-hidden="true" />{{ t('projects.lifecycle.restore') }}</button>
              <button v-if="project.lifecycle === 'archived'" type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="lifeBusy" data-testid="project-duplicate" @click="duplicating = true"><Copy :size="15" aria-hidden="true" />{{ t('projects.lifecycle.duplicate') }}</button>
              <button v-if="project.lifecycle === 'archived'" type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="project-trash" @click="removing = 'trash'"><Trash2 :size="15" aria-hidden="true" />{{ t('projects.lifecycle.trash') }}</button>
              <button v-if="project.lifecycle === 'trash'" type="button" class="at-btn at-btn--danger at-btn--sm" data-testid="project-purge" @click="removing = 'purge'"><Trash2 :size="15" aria-hidden="true" />{{ t('projects.lifecycle.purge') }}</button>
            </div>
            <div v-else class="ph__acts">
              <button v-if="!isOpen" type="button" class="at-btn at-btn--primary at-btn--sm" :disabled="opening" :aria-busy="opening" data-testid="project-open" @click="open(project.id)">
                <FolderOpen :size="15" aria-hidden="true" />{{ t('projects.open') }}
              </button>
              <template v-else>
                <button type="button" class="at-btn at-btn--primary at-btn--sm" @click="openStudyArea()"><MapPinned :size="15" aria-hidden="true" />{{ t('projects.openStudyArea') }}</button>
                <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="openStudio()"><ExternalLink :size="15" aria-hidden="true" />{{ t('projects.openStudio') }}</button>
              </template>
              <span class="ph__sep" aria-hidden="true" />
              <button type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="project-edit" @click="form = 'edit'"><Pencil :size="15" aria-hidden="true" />{{ t('projects.edit') }}</button>
              <button v-if="isOpen" type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="project-close" @click="closeProject"><X :size="15" aria-hidden="true" />{{ t('projects.close') }}</button>
              <span class="ph__sep" aria-hidden="true" />
              <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="lifeBusy" :title="t('projects.lifecycle.duplicateHint')" data-testid="project-duplicate" @click="duplicating = true"><Copy :size="15" aria-hidden="true" />{{ t('projects.lifecycle.duplicate') }}</button>
              <button type="button" class="at-btn at-btn--quiet at-btn--sm" :disabled="lifeBusy" :title="t('projects.lifecycle.archiveHint')" data-testid="project-archive" @click="lifecycleAction('archive', project.id)"><Archive :size="15" aria-hidden="true" />{{ t('projects.lifecycle.archive') }}</button>
              <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('projects.lifecycle.trashHint')" data-testid="project-trash" @click="removing = 'trash'"><Trash2 :size="15" aria-hidden="true" />{{ t('projects.lifecycle.trash') }}</button>
            </div>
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
        <QueryState v-if="pageState === 'loading' || pageState === 'error'" :loading="pageState === 'loading'" :error="detail.error.value" @retry="detail.refetch()" />
        <QueryState v-else-if="pageState === 'listError'" :loading="false" :error="projects.error.value" @retry="projects.refetch()" />
        <StateBlock v-else-if="pageState === 'empty'" kind="empty" :title="t('projects.noProjectsTitle')" :text="t('projects.noProjectsText')" data-testid="projects-first-launch">
          <button type="button" class="at-btn at-btn--primary at-btn--sm" data-testid="project-first-new" @click="form = 'create'"><Plus :size="15" aria-hidden="true" />{{ t('projects.new') }}</button>
          <button type="button" class="at-btn at-btn--secondary at-btn--sm" @click="show('import')"><DatabaseZap :size="15" aria-hidden="true" />{{ t('projects.migration.title') }}</button>
        </StateBlock>
        <StateBlock v-else-if="pageState === 'choose'" kind="empty" :title="t('projects.chooseProject')" :text="t('projects.chooseProjectText')" plain />
        <template v-else-if="project">
          <section class="sec" aria-labelledby="prj-areas">
            <div class="sec__head">
              <h3 id="prj-areas" class="sec__title">{{ t('projects.areas.title') }}</h3>
              <span class="sec__count num">{{ project.study_areas.length }}</span>
            </div>
            <StateBlock v-if="!project.study_areas.length" kind="empty" :title="t('projects.areas.emptyTitle')" :text="t('projects.areas.emptyText')" compact data-testid="project-no-areas">
              <button v-if="!readOnly" type="button" class="at-btn at-btn--secondary at-btn--sm" data-testid="project-add-area" @click="openStudyArea()"><MapPinned :size="15" aria-hidden="true" />{{ t('projects.areas.create') }}</button>
            </StateBlock>
            <ul v-else class="areas" data-testid="project-areas">
              <li v-for="a in project.study_areas" :key="a.id" class="areas__row">
                <div class="areas__main">
                  <bdi dir="ltr" class="areas__name">{{ a.name }}</bdi>
                  <span class="areas__meta">{{ role(a.role) }} · {{ a.approved ? t('projects.approved') : t('projects.notApproved') }}</span>
                </div>
                <bdi dir="ltr" class="areas__fact num">{{ (a.area_m2 / 1e6).toFixed(2) }} km²</bdi>
                <bdi dir="ltr" class="areas__fact num">{{ a.center_lat.toFixed(4) }}°N {{ a.center_lon.toFixed(4) }}°E</bdi>
                <span class="areas__acts">
                  <button type="button" class="at-btn at-btn--quiet at-btn--sm" @click="openStudyArea(a.name)"><MapPinned :size="15" aria-hidden="true" />{{ t('projects.openStudyArea') }}</button>
                  <button type="button" class="at-btn at-btn--quiet at-btn--sm" :title="t('projects.exportHint')" @click="exportOf(a.name, project.id)"><Download :size="15" aria-hidden="true" />{{ t('projects.export') }}</button>
                </span>
              </li>
            </ul>
          </section>

          <section class="sec" aria-labelledby="prj-exp">
            <div class="sec__head">
              <h3 id="prj-exp" class="sec__title">{{ t('projects.experiments.title') }}</h3>
              <span v-if="experiments.data.value" class="sec__count num">{{ projectExperiments.length }}</span>
            </div>
            <QueryState :loading="experiments.isLoading.value" :error="experiments.error.value" :empty="!projectExperiments.length" :empty-text="t('projects.experiments.empty')" compact @retry="experiments.refetch()">
              <ExperimentTable
                :experiments="projectExperiments"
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
              <span v-if="runs.data.value" class="sec__count num">{{ projectRuns.length }}</span>
              <span v-if="invalidRuns" class="at-tag at-tag--warn">{{ t('projects.runs.invalidCount', { n: invalidRuns }) }}</span>
              <span class="sec__fill" />
              <template v-if="selectedRuns.length">
                <span class="sec__sel num" aria-live="polite">{{ t('projects.runs.selected', { n: selectedRuns.length }) }}</span>
                <button type="button" class="at-btn at-btn--quiet at-btn--sm" data-testid="runs-clear" @click="selectedRuns = []"><X :size="14" aria-hidden="true" />{{ t('projects.runs.clear') }}</button>
              </template>
              <ExplainedAction :reason="compareReason(selectedRuns.length, t)">
                <button type="button" class="at-btn at-btn--secondary at-btn--sm" :disabled="selectedRuns.length < 2" :title="selectedRuns.length < 2 ? undefined : t('projects.runs.compareHint')" data-testid="runs-compare" @click="inProject(() => history.compare(selectedRuns))">
                  <GitCompare :size="15" aria-hidden="true" />{{ t('projects.runs.compare', { n: selectedRuns.length }) }}
                </button>
              </ExplainedAction>
            </div>
            <QueryState :loading="runs.isLoading.value" :error="runs.error.value" :empty="!projectRuns.length" :empty-text="t('projects.runs.empty')" compact @retry="runs.refetch()">
              <p v-if="referencedRuns.size" class="at-note" data-testid="runs-referenced-note">{{ t('projects.runs.referencedNote', { n: referencedRuns.size }) }}</p>
              <RunTable v-model:selected="selectedRuns" :runs="projectRuns" :colors="colors" :experiments="experiments.data.value ?? []" :lang="ui.lang" :busy="history.busy.value" :referenced="referencedRuns" @view="viewRun" @reopen="reopenRun" />
            </QueryState>
          </section>

          <section class="sec" aria-labelledby="prj-activity">
            <div class="sec__head">
              <h3 id="prj-activity" class="sec__title">{{ t('projects.activity.title') }}</h3>
            </div>
            <QueryState :loading="activity.isLoading.value" :error="activity.error.value" :empty="!activity.data.value?.length" :empty-text="t('projects.activity.empty')" compact @retry="activity.refetch()">
              <ol class="act" data-testid="project-activity">
                <li v-for="a in activity.data.value ?? []" :key="`${a.ts}-${a.entity_id}-${a.action}`" class="act__row">
                  <bdi dir="ltr" class="act__when num">{{ stamp(a.ts) }}</bdi>
                  <span class="act__what">{{ te(`projects.activity.actions.${a.action}`) ? t(`projects.activity.actions.${a.action}`) : a.action }} · {{ t(`projects.activity.entities.${a.entity}`) }}</span>
                  <bdi v-if="a.label" dir="auto" class="act__label">{{ a.label }}</bdi>
                </li>
              </ol>
            </QueryState>
          </section>
          <p class="prj__opened">
            <template v-if="project.last_opened_at">{{ t('projects.lastOpened') }} <bdi dir="ltr" class="num">{{ stamp(project.last_opened_at) }}</bdi> · </template>
            {{ t('projects.createdAt') }} <bdi dir="ltr" class="num">{{ stamp(project.created_at) }}</bdi>
          </p>
        </template>
      </template>
    </Folio>

    <ProjectFormDialog
      :open="form !== null"
      :mode="form ?? 'create'"
      :initial-name="form === 'edit' ? project?.name : ''"
      :initial-description="form === 'edit' ? project?.description : ''"
      :busy="formBusy"
      :error="formError"
      @update:open="(v) => !v && (form = null)"
      @submit="submitForm"
    />
    <ProjectRemoveDialog :project="removing && project ? { id: project.id, name: project.name } : null" :mode="removing ?? 'trash'" :busy="lifeBusy" :error="lifeError" @close="removing = null" @confirm="confirmRemove" />
    <ProjectTrashPurgeDialog
      :open="emptyTrashOpen"
      :busy="bulkPurgeBusy"
      :error="bulkPurgeError"
      @close="emptyTrashOpen = false"
      @confirm="confirmEmptyTrash"
    />
    <NameDialog
      :open="duplicating"
      :title="t('projects.lifecycle.duplicateTitle')"
      :note="t('projects.lifecycle.duplicateNote')"
      :initial="project ? t('projects.lifecycle.copyName', { name: project.name }) : ''"
      :action="t('projects.lifecycle.duplicate')"
      :busy="lifeBusy"
      @update:open="(v) => (duplicating = v)"
      @submit="submitDuplicate"
    />
    <v-dialog :model-value="!!switching" max-width="460" :aria-label="t('projects.switch.title')" @update:model-value="(v) => !v && (switching = null)">
      <div class="at-dialog" data-testid="project-switch-dialog">
        <div class="at-dialog__head"><h2 class="at-dialog__title">{{ t('projects.switch.title') }}</h2></div>
        <p class="at-dialog__text">{{ t('projects.switch.text') }}</p>
        <div class="at-dialog__actions">
          <button type="button" class="at-btn at-btn--quiet" @click="switching = null">{{ t('common.cancel') }}</button>
          <button type="button" class="at-btn at-btn--danger" data-testid="project-switch-confirm" @click="switching && open(switching.id, switching.then)">{{ t('projects.switch.confirm') }}</button>
        </div>
      </div>
    </v-dialog>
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
    <ProjectArchiveDialog :mode="archive" :area="exportArea" :project-id="exportProjectId" @close="archive = null" />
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

/* ---------------------------------------------------------------- Task 04: search, study areas, activity */
.ix__find {
  display: flex;
  gap: 6px;
  padding: 0 12px 10px 20px;
}
.ix__search {
  position: relative;
  display: flex;
  flex: 1;
  align-items: center;
  min-inline-size: 0;
}
.ix__search-icon {
  position: absolute;
  inset-inline-start: 9px;
  color: rgb(var(--v-theme-ink-3));
  pointer-events: none;
}
.ix__search input,
.ix__sort {
  block-size: 32px;
  border-radius: 8px;
  border: 1px solid rgb(var(--v-theme-field-border));
  background: rgb(var(--v-theme-surface-sunken));
  color: rgb(var(--v-theme-ink));
  font: inherit;
  font-size: 0.8125rem;
}
.ix__search input {
  inline-size: 100%;
  padding-inline: 28px 8px;
}
.ix__sort {
  max-inline-size: 8.5rem;
  padding-inline: 6px;
}
.ix__search input:focus-visible,
.ix__sort:focus-visible {
  border-color: rgb(var(--v-theme-ink));
  box-shadow: 0 0 0 1px rgb(var(--v-theme-ink));
  outline: none;
}
.ph__desc--quiet {
  color: rgb(var(--v-theme-ink-3));
}
.areas {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
  border-block-start: 1px solid rgb(var(--v-theme-border));
}
.areas__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 16px;
  padding-block: 10px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
}
.areas__main {
  display: grid;
  flex: 1 1 14rem;
  gap: 2px;
  min-inline-size: 0;
}
.areas__name {
  font-weight: 600;
  overflow-wrap: anywhere;
  justify-self: start;
}
.areas__meta,
.areas__fact {
  font-size: 0.8125rem;
  color: rgb(var(--v-theme-ink-2));
}
.areas__acts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.act {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.act__row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
  padding-block: 6px;
  border-block-end: 1px solid rgb(var(--v-theme-border));
  font-size: 0.8125rem;
}
.act__when {
  min-inline-size: 9.5rem;
  color: rgb(var(--v-theme-ink-3));
}
.act__what {
  color: rgb(var(--v-theme-ink-2));
}
.act__label {
  font-weight: 500;
  overflow-wrap: anywhere;
}
.prj__opened {
  padding-block: 18px 4px;
  font-size: 0.75rem;
  color: rgb(var(--v-theme-ink-3));
}
.ix__states {
  padding: 0 12px 10px 20px;
}
</style>
