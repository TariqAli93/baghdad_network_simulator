import { expect, test, type Page } from '@playwright/test'

/**
 * Phase 7 functional completion audit: the Projects screen's project register end to end, on TEMPORARY roots only.
 *
 * - BNS_E2E_FIXTURES (backend/tools/serve_temp_root.py): New project creates a study area through the Study Area form
 *   and it is listed as a project; "New project with this boundary" creates a copy whose rectangle and margin are the
 *   original's exactly (read back from the API), with nothing else copied.
 * - BNS_E2E_PHASE5_ROOT (backend/tools/serve_phase5_root.py): Export and Import from the Projects screen: the study
 *   district's archive is built and downloaded, checked back in and imported (idempotent: nothing to write).
 */
const fixtures = process.env.BNS_E2E_FIXTURES
const phase5 = process.env.BNS_E2E_PHASE5_ROOT
test.setTimeout(180_000)

async function english(page: Page, project?: string): Promise<void> {
  await page.addInitScript((a) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en', ...(a ? { activeProject: a } : {}) })), project ?? null)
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

  test('New project creates a study area; New project with this boundary copies its rectangle exactly', async ({ page, request }) => {
    const name = `p7_area_${Date.now().toString(36)}`
    await english(page)
    await page.goto('/projects')
    await page.getByTestId('project-new').click()
    await expect(page).toHaveURL(/\/study-area/)
    await expect(input(page, 'new-name')).toBeFocused()
    await input(page, 'num-lat').fill('33.31')
    await input(page, 'num-lon').fill('44.39')
    await input(page, 'num-width').fill('640')
    await input(page, 'num-height').fill('480')
    await input(page, 'new-margin').fill('120')
    await page.keyboard.press('Tab')
    await input(page, 'new-name').fill(name)
    await expect(page.getByTestId('proposal-rectangle')).toContainText('640.0 × 480.0 m')
    await expect(page.getByTestId('create-area')).toBeEnabled()
    await page.getByTestId('create-area').click()
    await expect(page.getByTestId('snapshot-file')).toBeVisible()

    // listed as a project at once (before any scene build has imported it into the database)
    await page.goto('/projects')
    const row = page.locator(`[data-project="${name}"]`)
    await expect(row).toBeVisible({ timeout: 20_000 })
    // with projects in the database the list is the database's, and an area it does not hold yet is marked pending;
    // with none, the list is the configured areas (no mark)
    const dbProjects = (await (await request.get('/api/v1/projects')).json()) as { legacy_area: string | null }[]
    if (dbProjects.length && !dbProjects.some((p) => p.legacy_area === name)) await expect(row.getByTestId('project-pending')).toHaveAttribute('data-origin', 'studio')
    else await expect(row.getByTestId('project-pending')).toHaveCount(0)
    // typed in, so recorded as entered (never "drawn"), and the header says so in the interface's language
    await row.click()
    await expect(page.getByTestId('project-creation')).toContainText('from an entered centre and size')

    // the copy: the form holds the original's boundary; the created area has exactly its rectangle and margin
    const before = ((await (await request.get('/api/v1/study-areas')).json()) as Area[]).find((a) => a.name === name)!
    expect(before.creation?.method).toBe('entered')
    await page.addInitScript((a) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en', activeProject: a })), name)
    await page.goto('/projects')
    await page.getByTestId('project-same-boundary').click()
    await expect(input(page, 'new-name')).toHaveValue(`${name}_copy`)
    await expect(page.getByTestId('copy-source')).toContainText(name)
    await expect(page.getByTestId('proposal-rectangle')).toContainText('640.0 × 480.0 m')
    await page.getByTestId('create-area').click()
    await expect(page.getByTestId('snapshot-file')).toBeVisible()
    const copy = ((await (await request.get('/api/v1/study-areas')).json()) as Area[]).find((a) => a.name === `${name}_copy`)!
    expect(copy).toBeTruthy()
    expect([copy.center_lat, copy.center_lon, copy.receiver_area_m, copy.margin_m]).toEqual([before.center_lat, before.center_lon, before.receiver_area_m, before.margin_m])
    // recorded as a copy of the original (checked by the server), not as a drawn or typed-in area
    expect(copy.creation).toMatchObject({ method: 'copied', copied_from: name })
    // only the boundary: the copy has no snapshot and no dataset of its own yet
    expect(copy.snapshot_present).toBe(false)
    expect(copy.variants).toEqual([])
  })
})

test.describe('the project register on a temporary root (archives)', () => {
  test.skip(!phase5, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')

  test('Projects › Export builds the archive; Projects › Import checks it and imports it (nothing to write)', async ({ page, request }) => {
    const areas = (await (await request.get('/api/v1/study-areas')).json()) as Area[]
    const area = areas.find((a) => a.name === 'tahrir_bab_al_sharqi_study') ?? areas[0]!
    await english(page, area.name)
    await page.goto('/projects')
    await page.getByTestId('project-export').click()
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
