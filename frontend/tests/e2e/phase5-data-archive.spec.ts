import { expect, test } from '@playwright/test'

/**
 * Project archives against a studio on a TEMPORARY root (backend/tools/serve_phase5_root.py): export the study
 * district, download it, check it back in (every file already here: nothing to write) and import it (idempotent).
 * A tampered archive is refused before anything is written. Skipped unless BNS_E2E_PHASE5_ROOT is set.
 */
const root = process.env.BNS_E2E_PHASE5_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')
test.setTimeout(180_000)

test('export, inspect and import a project archive; a tampered one is refused', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' })))
  await page.goto('/projects')
  await page.getByRole('button', { name: 'Settings' }).first().click()
  await page.getByTestId('open-data').click()
  await page.getByTestId('data-tab-archives').click()
  const panel = page.getByTestId('archive-panel')
  await panel.getByTestId('archive-export').click()
  await expect(panel.getByTestId('archive-built')).toContainText('.bnsproj', { timeout: 90_000 })
  const href = await panel.getByTestId('archive-built').locator('a').getAttribute('href')
  const body = await (await page.request.get(href!)).body()
  expect(body.subarray(0, 2).toString('latin1')).toBe('PK')

  await panel.getByTestId('archive-file').setInputFiles({ name: 'project.bnsproj', mimeType: 'application/zip', buffer: body })
  await panel.getByTestId('archive-inspect').click()
  await expect(panel.getByTestId('archive-plan')).toContainText('To write: 0 files')
  await panel.getByTestId('archive-import').click()
  await expect(panel.getByTestId('archive-imported')).toContainText('Written: 0 files')

  const tampered = Buffer.from(body)
  tampered[tampered.length - 30] ^= 0xff // corrupt the central directory
  await panel.getByTestId('archive-file').setInputFiles({ name: 'bad.bnsproj', mimeType: 'application/zip', buffer: tampered })
  await panel.getByTestId('archive-inspect').click()
  // the refusal in the interface's words (by its code), the server's English kept as a technical detail
  await expect(panel.getByRole('alert')).toContainText('nothing was written')
  await expect(panel.getByRole('alert')).not.toContainText('Failed:')
})
