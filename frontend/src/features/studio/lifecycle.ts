/**
 * The experiment's lifecycle in the Studio: New (from the research baseline), Save, Save as, Rename, Duplicate,
 * Delete; every write goes to the backend, which writes through bns.app.experiments and mirrors the experiment into
 * the database. A save names the version it was based on (modified_utc and SHA-256); 409 means the file changed
 * elsewhere: the conflict dialog shows the difference and lets the user reload that version or, after confirming,
 * save over it. Unsaved edits are kept as a draft (debounced autosave, A9) and offered back when the experiment is
 * opened again.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { computed, inject, provide, ref, shallowRef, watch, type InjectionKey } from 'vue'

import {
  createExperiment,
  deleteExperiment,
  deleteExperimentDraft,
  getExperimentDraft,
  getListExperimentsQueryKey,
  putExperimentDraft,
  renameExperiment,
  saveExperiment,
  saveExperimentAs,
} from '@/api/generated/experiments/experiments'
import type { DraftOut, ExperimentWritten } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { changedElsewhere, deletedElsewhere } from '@/features/studio/data'
import { clone, signature, useStudioStore, type ExperimentConfig, type SavedVersion, type WriteBase } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

export const DRAFT_MS = 1500

export interface Conflict {
  current: ExperimentConfig
  modifiedUtc: string
  sha256: string
  difference: Difference | null
}

export interface Difference {
  fields: Record<string, [unknown, unknown]>
  stations: KeyedDifference
  carriers: KeyedDifference
}

export interface KeyedDifference {
  added: string[]
  removed: string[]
  changed: Record<string, Record<string, [unknown, unknown]>>
  order: [string[], string[]] | null
}

/** the number of changes a structured difference lists */
export function changes(d: Difference | null): number {
  if (!d) return 0
  const keyed = (k: KeyedDifference) => k.added.length + k.removed.length + Object.values(k.changed).reduce((n, c) => n + Object.keys(c).length, 0) + (k.order ? 1 : 0)
  return Object.keys(d.fields).length + keyed(d.stations) + keyed(d.carriers)
}

/**
 * The version a draft's edits started from when it is not the saved one (null: the draft is based on the saved
 * version). Restoring an outdated draft keeps this base, so the save answers 409 with the difference instead of
 * silently reverting what was saved meanwhile. A draft without a checksum (older drafts) is judged by its time.
 */
export function draftBase(draft: Pick<DraftOut, 'base_modified_utc' | 'base_sha256'>, saved: SavedVersion): WriteBase | null {
  const sameTime = draft.base_modified_utc === saved.config.modified_utc
  const sameSha = !draft.base_sha256 || draft.base_sha256 === saved.sha256
  return sameTime && sameSha ? null : { modified_utc: draft.base_modified_utc ?? '', sha256: draft.base_sha256 ?? '' }
}

/** a draft worth offering: other edits than the saved configuration */
export function recoverable(draft: DraftOut | null, saved: ExperimentConfig | null): boolean {
  return !!draft && !!saved && signature(draft.config as unknown as ExperimentConfig) !== signature(saved)
}

function createLifecycle() {
  const studio = useStudioStore()
  const ui = useUiStore()          // new experiments belong to the open project (Task 05)
  const client = useQueryClient()
  const busy = ref(false)
  const conflict = shallowRef<Conflict | null>(null)
  const draft = shallowRef<DraftOut | null>(null)
  const message = ref<{ text: string; params?: Record<string, unknown>; error?: boolean } | null>(null)
  /** errors of the last refused save (422: the core's codes) */
  const refused = ref<{ code: string; message: string }[]>([])
  let draftTimer: ReturnType<typeof setTimeout> | null = null
  let draftFor: string | null = null
  /** the draft request in flight: aborted by a save (its answer would recreate a stale draft) */
  let draftRequest: AbortController | null = null
  /** the experiment this session wrote a draft for, and that write: deleted when the copy is clean again */
  let draftWritten: { id: string; write: Promise<unknown> } | null = null

  function stopDraftWrites(): void {
    if (draftTimer) clearTimeout(draftTimer)
    draftTimer = null
    draftRequest?.abort()
    draftRequest = null
    draftWritten = null // a save or a deletion drops the server's draft itself
  }

  function refreshLists(): void {
    void client.invalidateQueries({ queryKey: getListExperimentsQueryKey() })
  }

  function fail(e: unknown): void {
    if (e instanceof ApiError && e.status === 409 && e.code === 'experiment_conflict') {
      const d = e.details as { current: ExperimentConfig; modified_utc: string; sha256: string; difference: Difference | null }
      conflict.value = { current: d.current, modifiedUtc: d.modified_utc, sha256: d.sha256, difference: d.difference }
      return
    }
    if (e instanceof ApiError && e.status === 422 && Array.isArray((e.details as { errors?: unknown }).errors)) {
      refused.value = (e.details as { errors: { code: string; message: string }[] }).errors
      message.value = { text: 'studio.lifecycle.refused', error: true }
      return
    }
    message.value = { text: 'studio.lifecycle.failed', params: { error: e instanceof Error ? e.message : String(e) }, error: true }
  }

  function written(w: ExperimentWritten): { config: ExperimentConfig; sha256: string } {
    return { config: w.config as unknown as ExperimentConfig, sha256: w.sha256 }
  }

  /** Save (Ctrl+S): the working copy over the version it started from; true when saved */
  async function save(over?: Conflict): Promise<boolean> {
    const base = studio.writeBase
    const config = studio.config
    if (!base || !config || busy.value) return false
    busy.value = true
    refused.value = []
    const sent = clone(config)
    stopDraftWrites()
    try {
      const w = await saveExperiment(config.experiment_id, {
        config: sent as never,
        base_modified_utc: over ? over.modifiedUtc : base.modified_utc,
        base_sha256: over ? over.sha256 : base.sha256,
      })
      stopDraftWrites()
      studio.markSaved(written(w), sent)
      conflict.value = null
      changedElsewhere.value = null
      draft.value = null
      message.value = { text: 'studio.lifecycle.saved', params: { name: w.config.name } }
      refreshLists()
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  /** the conflict dialog: take the other version (the edits are dropped) */
  function reloadTheirs(): void {
    const c = conflict.value
    if (!c) return
    studio.load({ config: c.current, sha256: c.sha256 })
    conflict.value = null
    changedElsewhere.value = null
    void dropDraft()
  }

  /** the conflict dialog, after confirming: save the working copy over the other version */
  async function keepMine(): Promise<boolean> {
    const c = conflict.value
    return c ? save(c) : false
  }

  async function open(id: string, version?: { config: ExperimentConfig; sha256: string }): Promise<void> {
    studio.experimentId = id
    if (version) {
      studio.load(version)
      ui.activeArea = version.config.area
    }
    refreshLists()
  }

  /** a new experiment: from the research baseline (preview profile), or from a template (A13: GET /templates) */
  async function create(name: string, area?: string, template?: string): Promise<boolean> {
    busy.value = true
    try {
      const target = area ?? ui.activeArea ?? studio.config?.area
      if (!target) throw new Error('Select a study area with a built scene first')
      const variant = ui.sceneVersions[JSON.stringify([ui.projectId, target])]
      const w = await createExperiment({ name, area: target, ...(variant ? { variant } : {}), project_id: ui.projectId, ...(template ? { template } : {}) })
      await open(w.experiment_id, written(w))
      message.value = { text: 'studio.lifecycle.created', params: { name } }
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  async function saveAs(name: string): Promise<boolean> {
    const config = studio.config
    if (!config) return false
    busy.value = true
    try {
      const w = await saveExperimentAs(config.experiment_id, { config: clone(config) as never, name, project_id: ui.projectId })
      deletedElsewhere.value = false
      await open(w.experiment_id, written(w))
      message.value = { text: 'studio.lifecycle.saved', params: { name } }
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  async function duplicate(name: string): Promise<boolean> {
    const id = studio.experimentId
    if (!id) return false
    busy.value = true
    try {
      const w = await createExperiment({ name, duplicate_of: id, project_id: ui.projectId })
      await open(w.experiment_id, written(w))
      message.value = { text: 'studio.lifecycle.duplicated', params: { name } }
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  async function rename(name: string): Promise<boolean> {
    const base = studio.saved
    if (!base) return false
    busy.value = true
    try {
      const w = await renameExperiment(base.config.experiment_id, { name, base_modified_utc: base.config.modified_utc, base_sha256: base.sha256 })
      // the saved file is renamed; the working copy takes the new name and the new version
      const edits = studio.dirty ? clone(studio.config) : null
      studio.markSaved(written(w), (studio.config as ExperimentConfig) ?? (w.config as unknown as ExperimentConfig))
      if (edits && studio.config) studio.config = { ...edits, name, modified_utc: w.config.modified_utc as string }
      message.value = { text: 'studio.lifecycle.renamed', params: { name } }
      refreshLists()
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  async function remove(): Promise<boolean> {
    const base = studio.saved
    if (!base) return false
    busy.value = true
    try {
      await deleteExperiment(base.config.experiment_id, { base_modified_utc: base.config.modified_utc, base_sha256: base.sha256 })
      studio.experimentId = null
      studio.saved = null
      studio.config = null
      message.value = { text: 'studio.lifecycle.deleted', params: { name: base.config.name } }
      refreshLists()
      return true
    } catch (e) {
      fail(e)
      return false
    } finally {
      busy.value = false
    }
  }

  // ---------------------------------------------------------------- drafts
  async function dropDraft(): Promise<void> {
    const id = studio.experimentId
    draft.value = null
    if (id) await deleteExperimentDraft(id).catch(() => undefined)
  }

  /** the draft's edits become the working copy; an outdated draft keeps its own base (the save then answers 409) */
  function restoreDraft(): void {
    const d = draft.value
    const saved = studio.saved
    if (!d || !saved) return
    studio.edit((c) => Object.assign(c, clone(d.config as unknown as ExperimentConfig), { modified_utc: saved.config.modified_utc }))
    studio.restoredBase = draftBase(d, saved)
    draft.value = null
  }

  /** when an experiment is opened: is there a draft of other edits? */
  watch(
    () => studio.saved?.config.experiment_id ?? null,
    async (id) => {
      draft.value = null
      draftFor = id
      if (!id) return
      try {
        const d = (await getExperimentDraft(id)) as DraftOut | null
        if (draftFor === id && recoverable(d, studio.saved?.config ?? null)) draft.value = d
      } catch {
        /* the draft could not be read: nothing is offered */
      }
    },
    { immediate: true },
  )

  /** autosave the unsaved edits (debounced); a clean copy needs no draft */
  watch(
    () => [signature(studio.config), studio.dirty] as const,
    ([, dirty]) => {
      if (draftTimer) clearTimeout(draftTimer)
      if (draft.value) return
      if (!dirty) {
        // every edit undone or reverted: the draft written for them would offer back edits the user took back (Phase 7
        // audit). It is deleted once its own write has finished, so the deletion never overtakes it.
        const written = draftWritten
        draftWritten = null
        if (written && written.id === studio.config?.experiment_id) void written.write.finally(() => deleteExperimentDraft(written.id).catch(() => undefined))
        return
      }
      draftTimer = setTimeout(() => {
        draftTimer = null
        const config = studio.config
        const base = studio.writeBase
        if (!config || !base || !studio.dirty) return
        // one draft per experiment, based on the version the edits started from; the server refuses a draft older
        // than the saved file (409 draft_outdated: nothing to keep), and a save aborts a request still in flight
        draftRequest?.abort()
        const request = new AbortController()
        draftRequest = request
        const write = putExperimentDraft(config.experiment_id, { config: clone(config) as never, base_modified_utc: base.modified_utc, base_sha256: base.sha256 }, request.signal)
          .catch(() => undefined)
          .finally(() => draftRequest === request && (draftRequest = null))
        draftWritten = { id: config.experiment_id, write }
      }, DRAFT_MS)
    },
  )

  const draftOutdated = computed(() => !!draft.value && !!studio.saved && draftBase(draft.value, studio.saved) !== null)

  return { busy, conflict, draft, draftOutdated, message, refused, save, reloadTheirs, keepMine, create, saveAs, duplicate, rename, remove, restoreDraft, dropDraft }
}

export type Lifecycle = ReturnType<typeof createLifecycle>
const KEY: InjectionKey<Lifecycle> = Symbol('studio-lifecycle')

export function provideLifecycle(): Lifecycle {
  const l = createLifecycle()
  provide(KEY, l)
  return l
}

export function useLifecycle(): Lifecycle {
  const l = inject(KEY)
  if (!l) throw new Error('useLifecycle() outside the Studio page')
  return l
}
