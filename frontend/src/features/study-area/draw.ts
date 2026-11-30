/**
 * Terra Draw on the studio map (polygon, rectangle, circle, select/edit). The drawn outlines live only in this
 * browser; each finished or edited outline is handed to the caller, which asks the backend to measure it.
 * snapshot()/restore() copy and put back every outline (undo/redo of the drawing, A1).
 */
import type { Map as MlMap } from 'maplibre-gl'
import {
  TerraDraw,
  TerraDrawCircleMode,
  TerraDrawPolygonMode,
  TerraDrawRectangleMode,
  TerraDrawSelectMode,
  type GeoJSONStoreFeatures,
  type HexColor,
} from 'terra-draw'
import { TerraDrawMapLibreGLAdapter } from 'terra-draw-maplibre-gl-adapter'

import type { DrawnFeature } from '@/features/study-area/geometry'
import type { DrawTool } from '@/features/study-area/store'

export interface DrawColors {
  accent: string
  ink: string
  surface: string
}

export interface DrawEvents {
  /** a shape was drawn (action "draw") or edited in select mode */
  finish: (id: string, feature: DrawnFeature, drawn: boolean) => void
  select: (id: string) => void
  deselect: () => void
  deleted: (ids: string[]) => void
}

function hex(c: string, fallback: HexColor): HexColor {
  return /^#[0-9a-f]{6}$/i.test(c) ? (c as HexColor) : fallback
}

function styles(c: DrawColors) {
  const accent = hex(c.accent, '#4146c8')
  const surface = hex(c.surface, '#ffffff')
  const area = { fillColor: accent, fillOpacity: 0.12, outlineColor: accent, outlineWidth: 2, outlineOpacity: 1 }
  const point = { coordinatePointColor: surface, coordinatePointOutlineColor: accent, coordinatePointWidth: 4, coordinatePointOutlineWidth: 2 }
  return {
    polygon: { ...area, ...point, closingPointColor: surface, closingPointOutlineColor: accent, closingPointWidth: 5, closingPointOutlineWidth: 2 },
    rectangle: { ...area, ...point },
    circle: { ...area },
    select: {
      selectedPolygonColor: accent,
      selectedPolygonFillOpacity: 0.2,
      selectedPolygonOutlineColor: accent,
      selectedPolygonOutlineWidth: 3,
      selectionPointColor: surface,
      selectionPointOutlineColor: accent,
      selectionPointWidth: 5,
      selectionPointOutlineWidth: 2,
      midPointColor: accent,
      midPointOutlineColor: surface,
      midPointWidth: 3,
      midPointOutlineWidth: 1,
    },
  }
}

export function toDrawn(f: GeoJSONStoreFeatures): DrawnFeature {
  return { geometry: { type: f.geometry.type, coordinates: 'coordinates' in f.geometry ? f.geometry.coordinates : undefined }, properties: { ...f.properties } }
}

export function createAreaDraw(map: MlMap, colors: DrawColors, on: DrawEvents) {
  const s = styles(colors)
  const draw = new TerraDraw({
    adapter: new TerraDrawMapLibreGLAdapter({ map, coordinatePrecision: 9 }),
    modes: [
      // validity is judged by the backend (shapely), so a self-intersecting outline is drawn and reported
      new TerraDrawPolygonMode({ styles: s.polygon, keyEvents: { cancel: 'Escape', finish: 'Enter' } }),
      new TerraDrawRectangleMode({ styles: s.rectangle, keyEvents: { cancel: 'Escape', finish: 'Enter' } }),
      new TerraDrawCircleMode({ styles: s.circle, keyEvents: { cancel: 'Escape', finish: 'Enter' }, segments: 64 }),
      new TerraDrawSelectMode({
        styles: s.select,
        // the screen's own shortcuts delete and deselect; Terra Draw's defaults (Ctrl+R, Ctrl+S) are browser keys
        keyEvents: null,
        flags: {
          polygon: { feature: { draggable: true, coordinates: { draggable: true, midpoints: true, deletable: true } } },
          rectangle: { feature: { draggable: true, coordinates: { resizable: 'opposite' } } },
          circle: { feature: { draggable: true } },
        },
      }),
    ],
  })

  draw.on('finish', (id, ctx) => {
    const f = draw.getSnapshotFeature(id)
    if (f) on.finish(String(id), toDrawn(f), ctx.action === 'draw')
  })
  draw.on('select', (id) => on.select(String(id)))
  draw.on('deselect', () => on.deselect())
  draw.on('change', (ids, type) => {
    if (type === 'delete') on.deleted(ids.map(String))
  })
  draw.start()

  function setTool(tool: DrawTool): void {
    if (draw.enabled && draw.getMode() !== tool) draw.setMode(tool)
  }

  return {
    setTool,
    select(id: string): void {
      if (draw.hasFeature(id)) draw.selectFeature(id)
    },
    remove(ids: string[]): void {
      const present = ids.filter((id) => draw.hasFeature(id))
      if (present.length) draw.removeFeatures(present)
    },
    clear(): void {
      const ids = draw.getSnapshot().map((f) => String(f.id))
      if (ids.length) draw.removeFeatures(ids)
    },
    /** a copy of every drawn outline (for undo/redo) */
    snapshot(): GeoJSONStoreFeatures[] {
      return draw.getSnapshot().map((f) => {
        const copy = JSON.parse(JSON.stringify(f)) as GeoJSONStoreFeatures
        delete (copy.properties as Record<string, unknown>).selected
        return copy
      })
    },
    /**
     * an outline drawn with the keyboard (keyboardDraw.ts) added as if drawn: Terra Draw validates it by its mode's
     * rules; the id, or Terra Draw's reason when it refuses the shape
     */
    add(feature: { type: 'Feature'; geometry: { type: 'Polygon'; coordinates: [number, number][][] }; properties: Record<string, unknown> }): { id: string } | { reason: string } {
      if (draw.enabled && draw.getMode() !== 'select') draw.setMode('select')
      const id = draw.getFeatureId()
      const [result] = draw.addFeatures([{ ...feature, id } as unknown as GeoJSONStoreFeatures])
      return result?.valid ? { id: String(id) } : { reason: result?.reason ?? 'refused' }
    },
    /** the stored feature of an id (to measure an outline added with the keyboard) */
    feature(id: string): DrawnFeature | null {
      const f = draw.getSnapshotFeature(id)
      return f ? toDrawn(f) : null
    },
    /** replace the drawn outlines by a snapshot (undo/redo); Terra Draw reports the removals as deletions */
    restore(features: GeoJSONStoreFeatures[]): void {
      if (draw.enabled && draw.getMode() !== 'select') draw.setMode('select') // ends a shape being drawn
      const ids = draw.getSnapshot().map((f) => String(f.id))
      if (ids.length) draw.removeFeatures(ids)
      if (features.length) draw.addFeatures(JSON.parse(JSON.stringify(features)) as GeoJSONStoreFeatures[])
    },
    restyle(c: DrawColors): void {
      const next = styles(c)
      draw.updateModeOptions<typeof TerraDrawPolygonMode>('polygon', { styles: next.polygon })
      draw.updateModeOptions<typeof TerraDrawRectangleMode>('rectangle', { styles: next.rectangle })
      draw.updateModeOptions<typeof TerraDrawCircleMode>('circle', { styles: next.circle })
      draw.updateModeOptions<typeof TerraDrawSelectMode>('select', { styles: next.select })
    },
    dispose(): void {
      if (draw.enabled) draw.stop()
    },
  }
}

export type AreaDraw = ReturnType<typeof createAreaDraw>
