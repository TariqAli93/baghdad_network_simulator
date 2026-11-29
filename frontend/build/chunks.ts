/**
 * Vendor chunks of the production build (vite.config.ts, rolldown `output.codeSplitting.groups`).
 *
 * Phase 6 measurement (docs/web-studio/phase6-frontend.md): the former `manualChunks(id)` matched substrings, and a
 * rolldown group also takes the dependencies of what it matches. The "echarts" chunk therefore carried Vue's runtime
 * (vue-echarts imports vue), so every screen loaded and evaluated ECharts at start-up, and the "maplibre" chunk carried
 * Terra Draw ("terra-draw-maplibre-gl-adapter" contains "maplibre-gl"). Groups now match whole package names, and
 * Vue has its own group of the highest priority, so no library group can capture it.
 */

/** the npm package a module id belongs to (`@scope/name` or `name`; the innermost one when nested), null for sources */
export function packageOf(id: string): string | null {
  const re = /[\\/]node_modules[\\/]((?:@[^\\/]+[\\/])?[^\\/]+)/g
  let last: string | null = null
  for (const m of id.matchAll(re)) last = m[1]!.replace(/\\/g, '/')
  return last === '.pnpm' ? null : last
}

/** in declaration order = priority: earlier groups take their modules first */
const GROUPS: { name: string; packages: (string | RegExp)[] }[] = [
  { name: 'vue', packages: ['vue', /^@vue\//] },
  { name: 'maplibre', packages: ['maplibre-gl'] },
  { name: 'terra-draw', packages: ['terra-draw', 'terra-draw-maplibre-gl-adapter'] },
  { name: 'echarts', packages: ['echarts', 'zrender', 'vue-echarts'] },
  { name: 'vuetify', packages: ['vuetify', /^@vuetify\//] },
]

/** Vuetify's component styles, compiled by vite-plugin-vuetify from virtual modules (`styles.configFile`) */
const VUETIFY_STYLES = /^\0?virtual:plugin-vuetify:/

/** the vendor chunk a module belongs to, or null (other packages and the project's sources: automatic splitting) */
export function vendorChunk(id: string): string | null {
  if (VUETIFY_STYLES.test(id)) return 'vuetify'
  const pkg = packageOf(id)
  if (!pkg) return null
  return GROUPS.find((g) => g.packages.some((p) => (typeof p === 'string' ? p === pkg : p.test(pkg))))?.name ?? null
}

export function chunkGroups(): { name: string; priority: number; test: (id: string) => boolean }[] {
  return GROUPS.map((g, i) => ({ name: g.name, priority: GROUPS.length - i, test: (id: string) => vendorChunk(id) === g.name }))
}
