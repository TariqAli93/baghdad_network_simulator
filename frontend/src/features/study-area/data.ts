/**
 * Server data of the Study Area screen, shared by its panels through the Vue Query cache: the active area
 * (prototype: the active project), the chosen height variant, its buildings and its data-quality report.
 */
import { computed } from 'vue'

import { useGetPresentation } from '@/api/generated/catalog/catalog'
import type { BuildingCollection } from '@/api/generated/model'
import { useGetQuality, useListBuildings } from '@/api/generated/study-areas/study-areas'
import type { FeatureCollection } from '@/features/map/StudioMap.vue'
import { defaultArea } from '@/features/projects/util'
import { useProjectAreas } from '@/features/projects/scope'
import { readReport } from '@/features/study-area/report'
import { useStudyAreaStore } from '@/features/study-area/store'
import { builtPrimary } from '@/features/study-area/variants'
import { useUiStore } from '@/stores/ui'

const FOREVER = { staleTime: Infinity, gcTime: 30 * 60_000 }

export function useStudyAreaData() {
  const ui = useUiStore()
  const store = useStudyAreaStore()

  const areas = useProjectAreas()
  const area = computed(() => defaultArea(areas.data.value ?? [], ui.activeArea))
  const areaName = computed(() => area.value?.name ?? '')
  const variant = computed(() => {
    const a = area.value
    if (!a) return ''
    const chosen = store.variantByArea[a.name]
    if (chosen && a.variants.includes(chosen)) return chosen
    // the area's default dataset only once its scene is built; otherwise the map shows the empty state
    return builtPrimary(a) || (a.variants[0] ?? '')
  })
  const enabled = computed(() => !!areaName.value && !!variant.value)

  const buildings = useListBuildings(areaName, variant, { query: { enabled, ...FOREVER } })
  const quality = useGetQuality(areaName, variant, { query: { enabled, staleTime: 5 * 60_000 } })
  const presentation = useGetPresentation({ query: FOREVER })
  const facts = computed(() => readReport(quality.data.value?.report))
  const featureCollection = computed(() => (buildings.data.value ? toFeatureCollection(buildings.data.value) : null))

  return { areas, area, areaName, variant, buildings, featureCollection, quality, facts, presentation }
}

/** the buildings as the map draws them (same features; properties keep the API's short names) */
export function toFeatureCollection(b: BuildingCollection): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: b.features.map((f) => ({
      type: 'Feature',
      geometry: { type: String(f.geometry.type ?? 'Polygon'), coordinates: f.geometry.coordinates },
      properties: { ...f.properties },
    })),
  }
}

/** licences of the footprints and heights shown (3D-GloBFP and GlobalBuildingAtlas when the variant uses them) */
export function attributionFor(variant: string): string {
  const parts = ['© OpenStreetMap contributors (ODbL)']
  if (variant.includes('3d_globfp')) parts.push('3D-GloBFP (CC BY 4.0)')
  if (variant.includes('gba')) parts.push('GlobalBuildingAtlas (CC BY-NC 4.0)')
  return parts.join(' · ')
}
