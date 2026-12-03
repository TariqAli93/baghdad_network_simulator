import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 7 functional completion audit: the Projects screen's project register end to end, on TEMPORARY roots only.
 *
 * - BNS_E2E_FIXTURES (backend/tools/serve_temp_root.py): create a project, add a study area through its Study Area
 *   screen, and check the recorded boundary and project ownership through the API.
 * - BNS_E2E_PHASE5_ROOT (backend/tools/serve_phase5_root.py): Export and Import from the Projects screen: the study
 *   district's archive is built and downloaded, checked back in and imported (idempotent: nothing to write).
 */
const fixtures = process.env.BNS_E2E_FIXTURES
const phase5 = process.env.BNS_E2E_PHASE5_ROOT
test.setTimeout(180_000)

async function english(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
}
const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

interface Area {
  name: string
  creation: { method: string; copied_from: string | null } | null
  center_lat: number
  center_lon: number
  receiver_area_m: number[]
  margin_m: number
  snapshot_present: boolean
  variants: string[]
}

test.describe('the project register on a temporary root (areas)', () => {
  test.skip(!fixtures, 'needs a studio on a temporary root: backend/tools/serve_temp_root.py (BNS_E2E_FIXTURES)')

  test('Create a project, then add a study area with its entered boundary', async ({ page, request }) => {
    const projectName = `p7_project_${Date.now().toString(36)}`
    const areaName = `p7_area_${Date.now().toString(36)}`
    await english(page)
    await page.goto('/projects')
    await page.getByTestId('project-new').click()
    await page.getByTestId('project-form-name').fill(projectName)
    await page.getByTestId('project-form-submit').click()
    await expect(page.getByTestId('project-title')).toHaveText(projectName)
    await page.getByTestId('project-add-area').click()
    await expect(page).toHaveURL(/\/study-area/)
    await page.getByTestId('tab-draw').click()
    await input(page, 'num-lat').fill('33.31')
    await input(page, 'num-lon').fill('44.39')
    await input(page, 'num-width').fill('640')
    await input(page, 'num-height').fill('480')
    await input(page, 'new-margin').fill('120')
    await input(page, 'new-name').fill(areaName)
    await expect(page.getByTestId('proposal-rectangle')).toContainText('640.0 × 480.0 m')
    await expect(page.getByTestId('create-area')).toBeEnabled()
    await page.getByTestId('create-area').click()
    await expect(page.getByTestId('snapshot-file')).toBeVisible()

    const area = ((await (await request.get('/api/v1/study-areas')).json()) as Area[]).find((a) => a.name === areaName)
    expect(area?.creation?.method).toBe('entered')
    const projects = (await (await request.get('/api/v1/projects')).json()) as {
      id: string
      name: string
      study_areas: { name: string }[]
    }[]
    expect(projects.find((p) => p.name === projectName)?.study_areas.map((a) => a.name)).toContain(areaName)
  })
})

test.describe('the project register on a temporary root (archives)', () => {
  test.skip(!phase5, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')
  // the isolated harness (playwright.config.ts) serves that root on its own port
  if (process.env.BNS_E2E_PHASE5_URL) test.use({ baseURL: process.env.BNS_E2E_PHASE5_URL })

  test('Projects › Export builds the archive; Projects › Import checks it and imports it (nothing to write)', async ({ page, request }) => {
    const areas = (await (await request.get('/api/v1/study-areas')).json()) as Area[]
    const area = areas.find((a) => a.name === 'tahrir_bab_al_sharqi_study') ?? areas[0]!
    const projects = (await (await request.get('/api/v1/projects')).json()) as { id: string; legacy_area: string | null }[]
    const project = projects.find((p) => p.legacy_area === area.name)
    test.skip(!project, `no database project for ${area.name}`)
    await english(page)
    await page.goto('/projects')
    await page.locator(`[data-project="${project!.id}"]`).click()
    await page.getByRole('button', { name: 'Export', exact: true }).click()
    const exp = page.getByTestId('project-export-dialog')
    await expect(exp).toContainText(area.name)
    await exp.getByTestId('archive-export').click()
    await expect(exp.getByTestId('archive-built')).toContainText('.bnsproj', { timeout: 90_000 })
    const href = await exp.getByTestId('archive-download').getAttribute('href')
    const body = await (await page.request.get(href!)).body()
    expect(body.subarray(0, 2).toString('latin1')).toBe('PK')
    await page.keyboard.press('Escape')

    await page.getByTestId('project-import').click()
    const imp = page.getByTestId('project-import-dialog')
    await imp.getByTestId('archive-file').setInputFiles({ name: 'project.bnsproj', mimeType: 'application/zip', buffer: body })
    await imp.getByTestId('archive-inspect').click()
    await expect(imp.getByTestId('archive-plan')).toContainText('To write: 0 files')
    await expect(imp.getByTestId('archive-plan')).toContainText(area.name)
    await imp.getByTestId('archive-import').click()
    await expect(imp.getByTestId('archive-imported')).toContainText('Written: 0 files')
  })
})
