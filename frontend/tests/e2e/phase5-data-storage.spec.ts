import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Data management against a studio on a TEMPORARY root (backend/tools/serve_phase5_root.py): storage use, a safe
 * cleanup moved to the recycle folder and restored, the artifact integrity check, a backup. Skipped unless
 * BNS_E2E_PHASE5_ROOT names that server's temporary repository root.
 */
const root = process.env.BNS_E2E_PHASE5_ROOT
test.skip(!root, 'needs a studio on a temporary root: backend/tools/serve_phase5_root.py (BNS_E2E_PHASE5_ROOT)')
test.setTimeout(120_000)

async function openData(page: Page): Promise<void> {
  await page.addInitScript(() => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: 'en' })))
  await page.goto('/projects')
  await page.getByRole('button', { name: 'Settings' }).first().click()
  await page.getByTestId('open-data').click()
  await expect(page.getByTestId('data-dialog')).toBeVisible()
}

test('storage: categories, a confirmed cleanup to the recycle folder, restore, integrity', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await openData(page)
  const panel = page.getByTestId('storage-panel')
  await expect(panel.getByTestId('storage-categories')).toContainText('Run folders')
  await expect(panel.locator('[data-category="pathgain_unreferenced"]')).toContainText('4.0 KiB')
  await panel.getByTestId('clean-pathgain_unreferenced').click()
  await expect(page.getByTestId('storage-confirm')).toContainText('Move 1 item(s)')
  await page.getByTestId('storage-confirm-yes').click()
  await expect(panel.getByTestId('recycle-restore')).toBeVisible()
  await expect(panel.locator('[data-category="pathgain_unreferenced"]')).toContainText('0 B')
  await panel.getByTestId('recycle-restore').click()
  await expect(panel.locator('[data-category="pathgain_unreferenced"]')).toContainText('4.0 KiB')
  await panel.getByTestId('verify-artifacts').click()
  await expect(panel.getByTestId('integrity-result')).toContainText('0 damaged')
  expect(errors, errors.join('\n')).toEqual([])
})

test('backups: back up now, listed and verified', async ({ page }) => {
  await openData(page)
  await page.getByTestId('data-tab-backups').click()
  await page.getByTestId('backup-make').click()
  await expect(page.getByTestId('backup-row').first()).toContainText('verified')
  await expect(page.getByTestId('backups-panel')).toContainText('python -m bns_studio.backup restore')
})
