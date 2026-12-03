import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Reports & Export against a studio on a TEMPORARY root (backend/tools/serve_phase4_root.py): the demonstration run
 * and a GlobalBuildingAtlas fixture run. Every export is built by the backend and downloaded as an artifact; the
 * parameters view opens a parameter's sources; the GBA run never offers its per-building files. Skipped unless
 * BNS_E2E_PHASE4_ROOT names that server's temporary repository root.
 */
const root = process.env.BNS_E2E_PHASE4_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase4_root.py (BNS_E2E_PHASE4_ROOT)')
test.setTimeout(120_000)

async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
}

test('exports of a run are built by the backend and download', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await english(page)
  await page.goto('/reports')
  // gate B (Atlas): the exports are the page's Export view (toolbar), beside the report and the parameters
  await page.getByTestId('reports-view').locator('[data-value="export"]').click()
  await expect(page.getByTestId('export-panel')).toBeVisible()
  await expect(page.getByTestId('recorded-files')).toContainText('summary.json')

  for (const [key, suffix] of [['zip', '.zip'], ['csv', '.csv'], ['geojson', '.geojson'], ['report', '.html']] as const) {
    await page.getByTestId(`export-${key}`).click()
    await expect(page.getByTestId(`download-${key}`)).toContainText(suffix, { timeout: 60_000 })
  }
  await page.getByTestId('export-geotiff').click()
  await expect(page.getByTestId('download-geotiff')).toContainText('.tif', { timeout: 60_000 })
  await page.getByTestId('export-figure').click()
  await expect(page.getByTestId('download-figure')).toContainText('.svg', { timeout: 60_000 })

  // the artifact is the file itself: a ZIP starts with PK, a GeoTIFF with II*
  const zipUrl = await page.getByTestId('download-zip').getAttribute('href')
  const zip = await page.request.get(zipUrl!)
  expect((await zip.body()).subarray(0, 2).toString('latin1')).toBe('PK')
  const tifUrl = await page.getByTestId('download-geotiff').getAttribute('href')
  const tif = await page.request.get(tifUrl!)
  expect((await tif.body()).subarray(0, 3).toString('latin1')).toBe('II*')

  // parameters with their sources
  await page.getByTestId('reports-view').locator('[data-value="parameters"]').click()
  await expect(page.getByTestId('parameters-section')).toBeVisible()
  await expect(page.getByTestId('radio-scenarios')).toContainText('dBm')
  await page.getByTestId('param-tx_power_dbm').click()
  await expect(page.getByTestId('source-panel')).toContainText('3GPP-TR38914')
  expect(errors, errors.join('\n')).toEqual([])
})

test.describe('in the project of the GlobalBuildingAtlas run', () => {
  test.use({ projectArea: 'tahrir_bab_al_sharqi_v2' })            // the GBA fixture run's area (fixtures.ts)

  test('a GlobalBuildingAtlas run offers no file with per-building heights', async ({ page }) => {
    await english(page)
    await page.goto('/reports')
    await page.getByRole('button', { name: /^Run/ }).first().click()
    await page.locator('.v-list-item', { hasText: 'osm+gba' }).first().click()
    await page.getByTestId('reports-view').locator('[data-value="export"]').click()
    await expect(page.getByTestId('gba-restricted')).toBeVisible()
    const files = page.getByTestId('recorded-files')
    await expect(files.locator('a', { hasText: 'manifest.json' })).toHaveCount(0)
    await expect(files.locator('a', { hasText: 'cells_nr_3500.csv' })).toHaveCount(1)
    await page.getByTestId('export-geojson').click()
    const href = await page.getByTestId('download-geojson').getAttribute('href', { timeout: 60_000 })
    const body = await (await page.request.get(href!)).json()
    expect(body.redacted.fields).toEqual(['antenna_height_m', 'roof_height_m'])
    expect(body.features.every((f: { properties: { roof_height_m: unknown } }) => f.properties.roof_height_m === null)).toBe(true)
  })
})
