import { expect, test } from './fixtures'

/**
 * Project archives against a studio on a TEMPORARY root (backend/tools/serve_phase5_root.py): export the study
 * district, download it, check it back in (every file already here: nothing to write) and import it (idempotent).
 * A tampered archive is refused before anything is written. Skipped unless BNS_E2E_PHASE5_ROOT is set.
 */
const root = process.env.BNS_E2E_PHASE5_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')
test.setTimeout(180_000)

test('export, inspect and import a project archive; a tampered one is refused', async ({ page, request }) => {
  const projects = (await (await request.get('/api/v1/projects')).json()) as { id: string; legacy_area: string | null }[]
  const project = projects.find((p) => p.legacy_area === 'tahrir_bab_al_sharqi_study')
  test.skip(!project, 'the temporary root has no database project for the study district')
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/projects')
  await page.locator(`[data-project="${project!.id}"]`).click()
  await page.getByRole('button', { name: 'Export', exact: true }).click()
  const exp = page.getByTestId('project-export-dialog')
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
  await imp.getByTestId('archive-import').click()
  await expect(imp.getByTestId('archive-imported')).toContainText('Written: 0 files')

  const tampered = Buffer.from(body)
  tampered[tampered.length - 30] ^= 0xff // corrupt the central directory
  await page.keyboard.press('Escape')
  await page.getByTestId('project-import').click()
  const tamperedImport = page.getByTestId('project-import-dialog')
  await tamperedImport.getByTestId('archive-file').setInputFiles({ name: 'bad.bnsproj', mimeType: 'application/zip', buffer: tampered })
  await tamperedImport.getByTestId('archive-inspect').click()
  // the refusal in the interface's words (by its code), the server's English kept as a technical detail
  await expect(tamperedImport.getByRole('alert')).toContainText('nothing was written')
  await expect(tamperedImport.getByRole('alert')).not.toContainText('Failed:')
})
