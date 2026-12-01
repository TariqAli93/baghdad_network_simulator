/** Map/coordinate placement uses the existing scientific workspace; a stale reply never edits another plan. */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { ApiError, request } from '@/api/http'
import { clone, signature, useStudioStore, type StationRecord } from '@/features/studio/store'
import { useUiStore } from '@/stores/ui'

export interface ManualPlacement {
  mount?: 'auto' | 'rooftop' | 'hypothetical'
  ground_height_m?: number | null
  carrier_ids?: string[]
}
interface Placed {
  station: StationRecord
  lon: number
  lat: number
}
const REFUSALS = ['outside', 'monument', 'rooftop_only', 'height_needed']

export function usePlacement() {
  const studio = useStudioStore()
  const ui = useUiStore()
  const { t } = useI18n()
  const message = ref<string | null>(null)
  const busy = ref(false)

  function explain(e: unknown): string {
    if (e instanceof ApiError) {
      const code = e.code.replace(/^placement_/, '')
      if (REFUSALS.includes(code)) return t(`studio.placement.${code}`)
      if (e.offline) return t('common.offline')
      return e.message
    }
    return String(e)
  }

  async function place(lon: number, lat: number, opts: ManualPlacement, mode: 'add' | 'move' | 'duplicate', id?: string): Promise<boolean> {
    const config = studio.config
    const project = ui.projectId
    if (!config || busy.value || (ui.activeArea && config.area !== ui.activeArea)) return false
    const current = config.stations.find((s) => s.station_id === id)
    if (mode !== 'add' && !current) return false
    const sent = signature(config)
    busy.value = true
    message.value = null
    try {
      const p = await request<Placed>({
        url: '/api/v1/experiments/' + encodeURIComponent(config.experiment_id) + '/placement',
        method: 'POST',
        data: {
          lon, lat, config: clone(config), project_id: project, ...opts,
          ...(mode === 'move' ? { station: clone(current) } : mode === 'duplicate' ? { duplicate_station_id: id } : {}),
        },
      })
      if (ui.projectId !== project || !studio.config || signature(studio.config) !== sent) {
        message.value = t('studio.actions.outdated')
        return false
      }
      const station = p.station
      studio.remember([{ x: station.x, y: station.y, lon: p.lon, lat: p.lat }])
      studio.edit((d) => {
        if (mode === 'move') {
          const i = d.stations.findIndex((s) => s.station_id === id)
          if (i >= 0) d.stations[i] = station
        } else d.stations.push(station)
      })
      studio.select(station.station_id)
      return true
    } catch (e) {
      message.value = explain(e)
      return false
    } finally {
      busy.value = false
    }
  }

  function add(lon: number, lat: number, opts: ManualPlacement = {}): Promise<boolean> {
    // New manual stations do not silently join every frequency. Existing legacy plans keep their semantics.
    const shown = studio.selectedCarriers.find((c) => c.id === studio.carrier)
    return place(lon, lat, { carrier_ids: shown ? [shown.id] : [], ...opts }, 'add')
  }
  function move(id: string, lon: number, lat: number, opts: ManualPlacement = {}): Promise<boolean> {
    return place(lon, lat, opts, 'move', id)
  }
  function duplicate(id: string, lon: number, lat: number, opts: ManualPlacement = {}): Promise<boolean> {
    return place(lon, lat, opts, 'duplicate', id)
  }
  return { add, move, duplicate, message, busy }
}
