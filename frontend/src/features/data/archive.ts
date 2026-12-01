/**
 * Project archives (.bnsproj, A3): the state and actions behind the export and import panels, shared by the Data
 * dialog and the Projects screen. Export publishes an artifact the browser downloads; import is always checked first
 * (POST /archives/inspect: every security check and the plan) and refused by the server on any conflict, or when the
 * archive's study area is not configured here with the same definition (centre, receiver area, margin, OSM snapshot).
 * Nothing is computed here.
 */
import { useQueryClient } from '@tanstack/vue-query'
import { ref, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { exportArchive } from '@/api/generated/data/data'
import type { ArchiveExport, ArchiveImport } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { importArchive, inspectArchive } from '@/features/data/api'
import type { ArchivePlan } from '@/features/data/schemas'
import { errorMessage } from '@/lib/format'
import { counted } from '@/lib/plural'

type T = (key: string, values?: Record<string, unknown>) => string
type Te = (key: string) => boolean

/** a refusal as shown: the interface's text for the server's code, the item it names (an identifier, shown as
 * recorded), and the server's English message as a technical detail (null when the text is the message itself) */
export interface ArchiveFailure {
  text: string
  item: string | null
  detail: string | null
}

/** the identifier a refusal names (bns_studio.services.archive: name, run, variant, key, building, target, names) */
function itemOf(details: Record<string, unknown>): string | null {
  for (const k of ['name', 'run', 'variant', 'key', 'building', 'target']) if (typeof details[k] === 'string' && details[k]) return details[k] as string
  if (Array.isArray(details.names) && details.names.length) return details.names.slice(0, 3).map(String).join(', ') + (details.names.length > 3 ? ', …' : '')
  return null
}

/** every code the server answers with (bns_studio.services.archive.ARCHIVE_CODES, as archive_<code>) has a text in
 * both languages (backend/tests/test_phase7_audit.py); anything else keeps the server's message */
export function archiveFailure(e: unknown, t: T, te: Te): ArchiveFailure {
  if (e instanceof ApiError && !e.offline && e.code?.startsWith('archive_')) {
    const key = `data.archives.codes.${e.code.slice('archive_'.length)}`
    const details = (e.details ?? {}) as Record<string, unknown>
    if (te(key)) return { text: t(key, { area: String(details.area ?? '') }), item: itemOf(details), detail: e.message || null }
  }
  return { text: t('data.common.failed', { message: errorMessage(e, t('common.offline')) }), item: null, detail: null }
}

/** a conflict of the import plan in the interface's language (its code), else the recorded English reason */
export function conflictText(c: { reason: string; code?: string }, t: T, te: Te): { text: string; recorded: boolean } {
  const key = `data.archives.conflictCodes.${c.code ?? ''}`
  return c.code && te(key) ? { text: t(key), recorded: false } : { text: c.reason, recorded: true }
}

/** the plan, the import's result and the built archive with their counts in the right plural forms */
export function planText(p: ArchivePlan, t: T, lang: string): string {
  return t('data.archives.plan', {
    area: p.area,
    runs: counted(t, lang, 'data.counts.runs', p.runs.length),
    experiments: counted(t, lang, 'data.counts.experiments', p.experiments.length),
    write: counted(t, lang, 'data.counts.files', p.write),
    skip: counted(t, lang, 'data.counts.files', p.skip),
    obs: counted(t, lang, 'data.counts.observations', p.observations_new),
  })
}
export function importedText(r: Pick<ArchiveImport, 'written' | 'skipped' | 'observations_added'>, t: T, lang: string): string {
  return t('data.archives.imported', {
    written: counted(t, lang, 'data.counts.files', r.written),
    skipped: counted(t, lang, 'data.counts.files', r.skipped),
    obs: counted(t, lang, 'data.counts.observations', r.observations_added),
  })
}
export function builtText(b: Pick<ArchiveExport, 'runs' | 'experiments' | 'files'>, size: string, t: T, lang: string): string {
  return t('data.archives.built', {
    runs: counted(t, lang, 'data.counts.runs', b.runs),
    experiments: counted(t, lang, 'data.counts.experiments', b.experiments),
    files: counted(t, lang, 'data.counts.files', b.files),
    size,
  })
}

function runner(busy: Ref<string | null>, failure: Ref<ArchiveFailure | null>, t: T, te: Te) {
  return async function run<V>(key: string, fn: () => Promise<V>): Promise<V | null> {
    busy.value = key
    failure.value = null
    try {
      return await fn()
    } catch (e) {
      failure.value = archiveFailure(e, t, te)
      return null
    } finally {
      busy.value = null
    }
  }
}

export function useArchiveExport() {
  const { t, te } = useI18n()
  const includeCache = ref(true)
  const includeScenes = ref(true)
  const includeSources = ref(true)
  const includeObservations = ref(true)
  const includeResults = ref(true)
  const allAreas = ref(true)
  const built = ref<ArchiveExport | null>(null)
  const busy = ref<string | null>(null)
  const failure = ref<ArchiveFailure | null>(null)
  const run = runner(busy, failure, t, te)
  async function make(area: string, projectId?: string | null): Promise<void> {
    built.value = null
    const body = { area, project_id: projectId ?? undefined, all_areas: !!projectId && allAreas.value,
      include_sources: includeSources.value, include_observations: includeObservations.value,
      run_ids: includeResults.value ? undefined : [], include_cache: includeCache.value && includeResults.value, include_scenes: includeScenes.value }
    built.value = await run('export', () => exportArchive(body))
  }
  return { includeCache, includeScenes, includeSources, includeObservations, includeResults, allAreas, built, busy, failure, make }
}

export function useArchiveImport() {
  const { t, te } = useI18n()
  const client = useQueryClient()
  const file = ref<File | null>(null)
  const plan = ref<ArchivePlan | null>(null)
  const result = ref<ArchiveImport | null>(null)
  const busy = ref<string | null>(null)
  const failure = ref<ArchiveFailure | null>(null)
  const run = runner(busy, failure, t, te)
  function choose(f: File | null): void {
    file.value = f
    plan.value = null
    result.value = null
    failure.value = null
  }
  async function inspect(): Promise<void> {
    if (file.value) plan.value = await run('inspect', () => inspectArchive(file.value!))
  }
  async function confirm(): Promise<void> {
    if (!file.value) return
    result.value = await run('import', () => importArchive(file.value!))
    // the import's own events refresh runs and experiments; the project list and areas are refreshed here as well
    if (result.value) for (const key of ['projects', 'study-areas', 'experiments', 'runs']) void client.invalidateQueries({ queryKey: ['api', 'v1', key] })
  }
  return { file, plan, result, busy, failure, choose, inspect, confirm }
}
