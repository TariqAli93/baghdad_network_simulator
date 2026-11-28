/**
 * Placing and moving stations through the scientific core (POST /experiments/{id}/placement →
 * bns.app.workspace.place / move): roof snapping, antenna height = roof + mast, and the core's refusals
 * (outside the area, on a monument, rooftop only, height needed). The working configuration travels with the
 * request, so the core numbers the new station after the stations of the working copy and uses its template. The
 * browser never invents radio values. Nothing is saved: the station becomes an (undoable) edit of the working copy.
 */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { placeStation } from '@/api/generated/experiments/experiments'
import { ApiError } from '@/api/http'
import { clone, useStudioStore, type StationRecord } from '@/features/studio/store'

const REFUSALS = ['outside', 'monument', 'rooftop_only', 'height_needed']

export function usePlacement() {
  const studio = useStudioStore()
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

  /** a new station where the core puts it for this map point (selected afterwards) */
  async function add(lon: number, lat: number): Promise<boolean> {
    const config = studio.config
    if (!config) return false
    busy.value = true
    try {
      const p = await placeStation(config.experiment_id, { lon, lat, config: clone(config) as never })
      const station = p.station as unknown as StationRecord
      studio.remember([{ x: station.x, y: station.y, lon: p.lon, lat: p.lat }])
      studio.edit((d) => d.stations.push(station))
      studio.select(station.station_id)
      return true
    } catch (e) {
      message.value = explain(e)
      return false
    } finally {
      busy.value = false
    }
  }

  /** a station moved to a map point (roof snapping again); false when the core refuses (the station stays) */
  async function move(id: string, lon: number, lat: number): Promise<boolean> {
    const config = studio.config
    const current = config?.stations.find((s) => s.station_id === id)
    if (!config || !current) return false
    busy.value = true
    try {
      const p = await placeStation(config.experiment_id, { lon, lat, station: clone(current) as never, config: clone(config) as never })
      const moved = p.station as unknown as StationRecord
      studio.remember([{ x: moved.x, y: moved.y, lon: p.lon, lat: p.lat }])
      // bns.app.workspace.move keeps the radio and antenna values; the station's own carriers stay as they were
      studio.edit((d) => {
        const i = d.stations.findIndex((s) => s.station_id === id)
        if (i >= 0) d.stations[i] = { ...moved, carriers: clone(current.carriers) }
      })
      return true
    } catch (e) {
      message.value = explain(e)
      return false
    } finally {
      busy.value = false
    }
  }

  return { add, move, message, busy }
}
