/**
 * Phase 7 gate A, Direction A ("Instrument"): every shot of the contract's table (docs/web-studio/phase7-prototypes.md)
 * from the real prototype on real data, at native resolution, into docs/web-studio/phase7/a/.
 *
 *   BNS_STUDIO_URL=http://127.0.0.1:<port> pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts direction-a
 *
 * Run it against a server with a temporary database (never the studio someone is using). Nothing is saved or
 * simulated: the shots select, inspect and fold only. The run ids are this computer's saved runs (2026-11-29).
 */
import { resolve } from 'node:path'

import { expect, test, type Page } from '@playwright/test'

import { prefer, settle, shot, shotDir, type Lang, type Theme } from './shots'

const DEMO = 'demo-research-baseline-network'
const DEMO_RUN = 'multi_site-tahrir_bab_al_sharqi_study-synthetic_urban_low-seed42+fp_3d_globfp-standard-4sites-ws-20261129T024922Z'
const MIXED = 'exp-20261127T200551-acceptance-mixed-generation-netw-43a0'
const VARIANT = 'exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662'
const VARIANT_RUN = 'multi_site-tahrir_bab_al_sharqi_study-synthetic_urban-seed42+fp_3d_globfp-preview-4sites-ws-20261127T205522Z'

type Panels = Partial<Record<'left' | 'right' | 'bottom', { size: number; collapsed: boolean }>>

async function open(page: Page, lang: Lang, theme: Theme, query: Record<string, string>, panels: Panels = {}): Promise<void> {
  await prefer(page, lang, theme, { panels: { 'proto-a': panels } })
  await page.goto(`/prototype/a?${new URLSearchParams(query).toString()}`)
  // the direction's chunk loads on this route only: allow a cold start
  await expect(page.getByTestId('proto-a')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('command-strip')).toBeVisible()
  // the experiment has loaded when its name is in the strip
  await expect(page.getByTestId('experiment-picker')).not.toHaveText(/^\s*$/)
}

/**
 * The map has drawn what the state shows: InstrumentMap marks its root data-idle="1" on MapLibre's idle event with
 * every tile loaded, and records whether the basemap, the buildings and the result raster were loaded by then. Every
 * Studio state shot here has a result layer, so all three must be there; the check repeats after the page is quiet
 * (a late answer marks the map busy again, and it must become idle with everything drawn once more).
 */
async function mapReady(page: Page): Promise<void> {
  const map = page.getByTestId('pa-map')
  await expect(page.getByTestId('legend')).toBeVisible({ timeout: 60_000 })
  for (let pass = 0; pass < 2; pass++) {
    await expect(map).toHaveAttribute('data-idle', '1', { timeout: 90_000 })
    await expect(map).toHaveAttribute('data-basemap', '1')
    await expect(map).toHaveAttribute('data-raster', '1')
    await expect(map).toHaveAttribute('data-buildings', /^[1-9]\d*$/)
    await settle(page, 600)
  }
}

const overview = { experiment: DEMO, run: DEMO_RUN, layer: 'sinr_db', carrier: 'lte_1800' }

test.describe.configure({ mode: 'serial' })

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light'], ['en', 'dark']] as const) {
  test(`overview ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, overview)
    await mapReady(page)
    await expect(page.getByTestId('result-state')).toHaveAttribute('data-kind', 'run')
    await shot(page, 'a', `${lang}-${theme}-overview`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`inspector ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: DEMO, select: 'S2', layer: 'sinr_db', carrier: 'lte_1800' })
    await expect(page.getByTestId('station-editor')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', `${lang}-${theme}-inspector`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'dark']] as const) {
  test(`mixed-generation ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: MIXED, select: 'BS-04', carrier: 'nr_3500', layer: 'sinr_db' })
    await expect(page.getByTestId('carrier-matrix')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', `${lang}-${theme}-mixed-generation`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`carrier ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: VARIANT, inspect: 'nr_3500.f3550b100', carrier: 'nr_3500.f3550b100', layer: 'sinr_db' })
    await expect(page.getByTestId('carrier-sheet')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', `${lang}-${theme}-carrier`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`results ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: VARIANT, run: VARIANT_RUN, carrier: 'nr_3500.f3550b100', layer: 'sinr_db', tab: 'summary' }, { bottom: { size: 560, collapsed: false } })
    await expect(page.getByTestId('metrics-table')).toBeVisible()
    await expect(page.getByTestId('cdf-sinr')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', `${lang}-${theme}-results`)
  })
}

test('panels ar-light-expanded', async ({ page }) => {
  await open(page, 'ar', 'light', { experiment: DEMO, select: 'S3', layer: 'sinr_db', carrier: 'lte_1800' })
  await mapReady(page)
  await shot(page, 'a', 'ar-light-expanded')
})

for (const theme of ['light', 'dark'] as const) {
  test(`panels ar-${theme}-collapsed`, async ({ page }) => {
    const folded = { size: 0, collapsed: true }
    await open(page, 'ar', theme, overview, { left: { ...folded, size: 296 }, right: { ...folded, size: 360 }, bottom: { ...folded, size: 248 } })
    await expect(page.getByTestId('edge-left')).toBeVisible()
    await expect(page.getByTestId('edge-bottom')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', `ar-${theme}-collapsed`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`design system ${lang}-${theme}`, async ({ page }) => {
    await prefer(page, lang, theme)
    await page.goto('/prototype/a/system')
    await expect(page.getByTestId('system-a')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByTestId('system-cdf')).toBeVisible({ timeout: 60_000 })
    await settle(page, 1200)
    // the whole page at native resolution: the viewport grows to the page's height
    const height = await page.getByTestId('system-a').evaluate((el) => el.scrollHeight)
    await page.setViewportSize({ width: 1920, height: Math.min(height, 12000) })
    await settle(page, 800)
    await page.screenshot({ path: resolve(shotDir('a'), `${lang}-${theme}-system.png`), fullPage: false, animations: 'disabled' })
  })
}

test.describe('density 1366 × 768', () => {
  test.use({ viewport: { width: 1366, height: 768 } })

  test('ar-light overview', async ({ page }) => {
    await open(page, 'ar', 'light', overview)
    await mapReady(page)
    await shot(page, 'a', 'ar-light-1366-overview')
  })

  test('en-dark inspector', async ({ page }) => {
    await open(page, 'en', 'dark', { experiment: DEMO, select: 'S2', layer: 'sinr_db', carrier: 'lte_1800' })
    await expect(page.getByTestId('station-editor')).toBeVisible()
    await mapReady(page)
    await shot(page, 'a', 'en-dark-1366-inspector')
  })
})
