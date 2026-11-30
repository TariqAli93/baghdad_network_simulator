/**
 * Project-driven Task 05 in the browser (own server, temporary BNS_WORKSPACE): archive and restore, duplicate,
 * trash with the dependency preview (records vs files), permanent deletion with the typed name, and the lists of
 * active, archived and trashed projects staying apart.
 */
import { expect, test, type Page } from '@playwright/test'

async function start(page: Page, lang: 'en' | 'ar' = 'en'): Promise<void> {
  await page.addInitScript((l) => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l }))
      sessionStorage.setItem('seeded', '1')
    }
  }, lang)
  await page.goto('/projects')
}

async function create(page: Page, name: string): Promise<void> {
  await page.getByTestId('project-new').click()
  await page.getByTestId('project-form-name').fill(name)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText(name)
}

async function show(page: Page, state: 'Active' | 'Archive' | 'Trash'): Promise<void> {
  await page.getByTestId('project-states').getByRole('radio', { name: state }).click()
}

test('archive, restore, duplicate, trash and delete keep the lists apart', async ({ page }) => {
  await start(page)
  await create(page, 'Lifecycle source')

  // archive: read-only and listed under Archive; the open project is closed
  await page.getByTestId('project-archive').click()
  await expect(page.getByTestId('project-readonly')).toBeVisible()
  await expect(page.getByTestId('shell-project-name')).toHaveCount(0)
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(0)
  await show(page, 'Archive')
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(1)
  await page.getByTestId('project-restore').click()
  await expect(page.getByTestId('project-readonly')).toHaveCount(0)
  await show(page, 'Active')
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(1)

  // duplicate: a new project marked as a duplicate; the source stays
  await page.locator('[role=option]', { hasText: 'Lifecycle source' }).click()
  await page.getByTestId('project-duplicate').click()
  await page.getByTestId('name-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText('Lifecycle source (copy)')
  await expect(page.getByTestId('project-duplicated')).toBeVisible()
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(2)

  // trash: the preview separates records from files; the project is restorable
  await page.getByTestId('project-trash').click()
  await expect(page.getByTestId('project-dependencies')).toBeVisible()
  await expect(page.getByTestId('project-files-kept')).toContainText('never deletes a file')
  await page.getByTestId('project-remove-confirm').click()
  await expect(page.getByTestId('project-remove-dialog')).toBeHidden()
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(1)

  // permanent deletion from the trash needs the exact name
  await show(page, 'Trash')
  await page.locator('[role=option]', { hasText: 'Lifecycle source (copy)' }).click()
  await page.getByTestId('project-purge').click()
  await expect(page.getByTestId('project-remove-confirm')).toBeDisabled()
  await page.getByTestId('project-purge-name').fill('lifecycle source (copy)')
  await expect(page.getByTestId('project-remove-confirm')).toBeDisabled()
  await page.getByTestId('project-purge-name').fill('Lifecycle source (copy)')
  await page.getByTestId('project-remove-confirm').click()
  await expect(page.getByTestId('project-state-empty')).toBeVisible()
  await show(page, 'Active')
  await expect(page.locator('[role=option]', { hasText: 'Lifecycle source' })).toHaveCount(1)
})

test('the lifecycle controls render in Arabic (right to left)', async ({ page }) => {
  await start(page, 'ar')
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.getByTestId('project-states')).toBeVisible()
})
