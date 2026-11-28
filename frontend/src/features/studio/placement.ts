/**
 * Placing and moving stations through the scientific core (POST /experiments/{id}/placement →
 * bns.app.workspace.place / move): roof snapping, antenna height = roof + mast, and the core's refusals
 * (outside the area, on a monument, rooftop only, height needed). The browser never invents radio values: a new
 * station takes the experiment's template (research baseline for anything it does not set). Nothing is saved.
 */
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { placeStation } from '@/api/generated/experiments/experiments'
import type { Placement } from '@/api/generated/model'
import { ApiError } from '@/api/http'
import { useStudioStore, type WorkingStation } from '@/features/studio/store'

const REFUSALS = ['outside', 'monument', 'rooftop_only', 'height_needed']

function fromPlacement(p: Placement, carriers: string[], previous?: WorkingStation): WorkingStation {
  const s = p.station as Record<string, unknown>
  const value = (k: string) => (typeof s[k] === 'number' ? (s[k] as number) : Number.NaN)
  const values = previous?.values ?? {
    tx_power_dbm: value('tx_power_dbm'),
    pattern: String(s.pattern),
    sectors: value('sectors'),
    azimuth_deg: value('azimuth_deg'),
    downtilt_deg: value('downtilt_deg'),
  }
  return {
    station_id: previous?.station_id ?? String(s.station_id),
    lon: p.lon,
    lat: p.lat,
    enabled: previous?.enabled ?? true,
    mount: String(s.mount),
    antenna_height_m: value('antenna_height_m'),
    building_id: (s.building_id as string | null) ?? null,
    carriers_mode: previous?.carriers_mode ?? 'all',
    values,
    carriers: previous?.carriers ?? carriers.map((c) => ({ carrier_id: c, enabled: true, ...values })),
    origin: String(s.origin ?? ''),
    record: { ...s, station_id: previous?.station_id ?? s.station_id },
    added: previous?.added ?? true,
  }
}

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
  async function add(lon: number, lat: number, carriers: string[]): Promise<boolean> {
    if (!studio.experimentId) return false
    busy.value = true
    try {
      const p = await placeStation(studio.experimentId, { lon, lat })
      const used = new Set(studio.stations.map((s) => s.station_id))
      let station = fromPlacement(p, carriers)
      // the core numbers from the saved stations; the working copy may already use that id
      for (let n = studio.stations.length + 1; used.has(station.station_id); n++) station = { ...station, station_id: `S${n}`, record: { ...station.record, station_id: `S${n}` } }
      studio.edit((d) => d.push(station))
      studio.selected = station.station_id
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
    const current = studio.stations.find((s) => s.station_id === id)
    if (!studio.experimentId || !current) return false
    busy.value = true
    try {
      // the station's current (possibly edited) values travel with it
      const record = { ...current.record, ...current.values, enabled: current.enabled }
      const p = await placeStation(studio.experimentId, { lon, lat, station: record })
      const moved = fromPlacement(p, [], current)
      studio.edit((d) => {
        const i = d.findIndex((s) => s.station_id === id)
        if (i >= 0) d[i] = { ...moved, values: current.values, carriers: current.carriers, carriers_mode: current.carriers_mode }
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
