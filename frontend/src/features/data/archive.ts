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

type T = (key: string, values?: Record<string, unknown>) => string
type Te = (key: string) => boolean

/** codes the server answers with (bns_studio.api.data._archive_error) that have a text of their own */
export function archiveFailure(e: unknown, t: T, te: Te): string {
  if (e instanceof ApiError && !e.offline && e.code?.startsWith('archive_')) {
    const key = `data.archives.codes.${e.code.slice('archive_'.length)}`
    if (te(key)) return t(key, { area: String((e.details as Record<string, unknown>)?.area ?? '') })
  }
  return t('data.common.failed', { message: errorMessage(e, t('common.offline')) })
}

function runner(busy: Ref<string | null>, failure: Ref<string | null>, t: T, te: Te) {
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
  const built = ref<ArchiveExport | null>(null)
  const busy = ref<string | null>(null)
  const failure = ref<string | null>(null)
  const run = runner(busy, failure, t, te)
  async function make(area: string): Promise<void> {
    built.value = null
    built.value = await run('export', () => exportArchive({ area, include_cache: includeCache.value, include_scenes: includeScenes.value }))
  }
  return { includeCache, includeScenes, built, busy, failure, make }
}

export function useArchiveImport() {
  const { t, te } = useI18n()
  const client = useQueryClient()
  const file = ref<File | null>(null)
  const plan = ref<ArchivePlan | null>(null)
  const result = ref<ArchiveImport | null>(null)
  const busy = ref<string | null>(null)
  const failure = ref<string | null>(null)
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
