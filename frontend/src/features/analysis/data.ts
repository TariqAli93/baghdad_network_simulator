/**
 * Server data of Analysis that the generated hooks cannot fetch as typed values: binary difference grids (B − A,
 * computed by bns.app.results.difference_map on the server) and file downloads/uploads of the MATLAB cross-check.
 */
import { useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import type { DifferenceMeta, MatlabComparison } from '@/api/generated/model'
import { api, request } from '@/api/http'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

export interface DifferenceQuery {
  a: string
  b: string
  carrier_a: string
  carrier_b: string
  layer: string
}

/** The A/B difference: metadata (with the core's colour limit and counts) and the Float32 cells; a refusal of the
 * backend (409 grids_differ, 422 layer_not_comparable) is the query's error. */
export function useDifference(q: Ref<DifferenceQuery | null>) {
  return useQuery({
    queryKey: ['difference', computed(() => q.value)],
    enabled: computed(() => !!q.value),
    ...FOREVER,
    retry: false,
    queryFn: async ({ signal }) => {
      const params = { ...q.value! } as Record<string, unknown>
      const meta = await api.get<DifferenceMeta>('/api/v1/analysis/difference/meta', params, signal)
      const qs = new URLSearchParams(params as Record<string, string>).toString()
      const bin = await api.binary(`/api/v1/analysis/difference?${qs}`, signal)
      if (bin.data.byteLength !== meta.meta.bytes) throw new Error(`grid size ${bin.data.byteLength} ≠ ${meta.meta.bytes}`)
      return { ...meta, values: new Float32Array(bin.data) }
    },
  })
}

function save(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** The MATLAB case package of a TR 38.901 comparison, built by the server in a temporary folder, saved as a ZIP. */
export async function downloadMatlabCase(folder: string, scenario: 'UMa' | 'UMi', perClass: number): Promise<string> {
  const blob = await request<Blob>({ url: '/api/v1/validation/matlab/export', method: 'POST', data: { folder, scenario, per_class: perClass }, responseType: 'blob' })
  const name = `${scenario.toLowerCase()}-${folder}.zip`
  save(blob, name)
  return name
}

/** MATLAB results of a case compared on the server (bns.validation.matlab_case); record=true writes the comparison. */
export function compareMatlab(caseName: string, file: File, record: boolean): Promise<MatlabComparison> {
  const form = new FormData()
  form.append('file', file)
  form.append('record', String(record))
  return request<MatlabComparison>({ url: `/api/v1/validation/matlab/${encodeURIComponent(caseName)}/compare`, method: 'POST', data: form })
}

/** A recorded file the server serves as is (selection_history.csv). */
export async function downloadFile(url: string, name: string): Promise<void> {
  save(await request<Blob>({ url, method: 'GET', responseType: 'blob' }), name)
}
