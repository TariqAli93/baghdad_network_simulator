import { describe, expect, it } from 'vitest'

import { chunkGroups, packageOf, vendorChunk } from '../../build/chunks'

const nm = (path: string) => `D:\\dev\\frontend\\node_modules\\${path.replace(/\//g, '\\')}`

describe('vendor chunks of the production build (Phase 6)', () => {
  it('names the npm package of a module id, scoped or not, the innermost one when nested, null for sources', () => {
    expect(packageOf(nm('maplibre-gl/dist/maplibre-gl.mjs'))).toBe('maplibre-gl')
    expect(packageOf('/x/node_modules/@vue/runtime-core/dist/runtime-core.esm-bundler.js')).toBe('@vue/runtime-core')
    expect(packageOf('/x/node_modules/vue-echarts/node_modules/vue-demi/lib/index.mjs')).toBe('vue-demi')
    expect(packageOf('/x/node_modules/.pnpm/zrender@6.0.0/node_modules/zrender/lib/core/util.js')).toBe('zrender')
    expect(packageOf('D:\\dev\\frontend\\src\\components\\Chart.vue')).toBeNull()
  })

  it('keeps each library in its own chunk and Vue apart, so no library chunk captures Vue', () => {
    expect(vendorChunk(nm('vue/dist/vue.runtime.esm-bundler.js'))).toBe('vue')
    expect(vendorChunk(nm('@vue/reactivity/dist/reactivity.esm-bundler.js'))).toBe('vue')
    expect(vendorChunk(nm('echarts/lib/chart/line.js'))).toBe('echarts')
    expect(vendorChunk(nm('zrender/lib/svg/Painter.js'))).toBe('echarts')
    expect(vendorChunk(nm('vue-echarts/dist/index.js'))).toBe('echarts')
    expect(vendorChunk(nm('maplibre-gl/dist/maplibre-gl.mjs'))).toBe('maplibre')
    expect(vendorChunk(nm('vuetify/lib/components/VBtn/VBtn.js'))).toBe('vuetify')
    expect(vendorChunk(nm('@vuetify/v0/dist/index.js'))).toBe('vuetify')
  })

  it("keeps Vuetify's styles (vite-plugin-vuetify virtual modules) in the vuetify chunk, so the CSS order is unchanged", () => {
    expect(vendorChunk('virtual:plugin-vuetify:components/VBtn/VBtn.sass')).toBe('vuetify')
    expect(vendorChunk('\0virtual:plugin-vuetify:styles/main.sass')).toBe('vuetify')
    expect(vendorChunk('virtual:other-plugin:thing')).toBeNull()
  })

  it('gives Terra Draw and its MapLibre adapter their own chunk (only the Study Area draws), never the map chunk', () => {
    expect(vendorChunk(nm('terra-draw/dist/terra-draw.module.js'))).toBe('terra-draw')
    expect(vendorChunk(nm('terra-draw-maplibre-gl-adapter/dist/terra-draw-maplibre-gl-adapter.module.js'))).toBe('terra-draw')
  })

  it('leaves everything else (other packages, project sources) to automatic splitting', () => {
    expect(vendorChunk(nm('zod/v4/classic/schemas.js'))).toBeNull()
    expect(vendorChunk(nm('vue-router/dist/vue-router.mjs'))).toBeNull()
    expect(vendorChunk(nm('vue-i18n/dist/vue-i18n.mjs'))).toBeNull()
    expect(vendorChunk('D:\\dev\\frontend\\src\\features\\map\\StudioMap.vue')).toBeNull()
  })

  it('lists one rolldown group per chunk, Vue first (highest priority), each testing only its own packages', () => {
    const groups = chunkGroups()
    expect(groups.map((g) => g.name)).toEqual(['vue', 'maplibre', 'terra-draw', 'echarts', 'vuetify'])
    const priorities = groups.map((g) => g.priority)
    expect([...priorities].sort((a, b) => b - a)).toEqual(priorities)
    expect(groups[0]!.test(nm('@vue/shared/dist/shared.esm-bundler.js'))).toBe(true)
    expect(groups[3]!.test(nm('@vue/shared/dist/shared.esm-bundler.js'))).toBe(false)
  })
})
