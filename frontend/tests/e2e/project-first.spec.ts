/**
 * Project-driven Task 04: Projects is the entry point. On an empty workspace (own server, temporary
 * BNS_WORKSPACE): the first-launch state, an empty project created with a name only, edited, opened, persisted across
 * a reload, a second project switched to, isolation of the two, and no screen without an open project. Both
 * languages (RTL/LTR) and both themes render the register.
 */
import { expect, test, type Page } from '@playwright/test'

async function fresh(page: Page, lang: 'en' | 'ar', theme: 'light' | 'dark' = 'light'): Promise<void> {
  await page.addInitScript(([l, th]) => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l, theme: th }))
      sessionStorage.setItem('seeded', '1')
    }
  }, [lang, theme])
}

async function create(page: Page, name: string, description = ''): Promise<void> {
  await page.getByTestId('project-new').click()
  await page.getByTestId('project-form-name').fill(name)
  if (description) await page.getByTestId('project-form-description').fill(description)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-form')).toBeHidden()
  await expect(page.getByTestId('project-title')).toHaveText(name)
}

test('an empty workspace starts on Projects with no project chosen', async ({ page }) => {
  await fresh(page, 'en')
  await page.goto('/')
  await expect(page).toHaveURL(/\/projects/)
  await expect(page.getByTestId('projects-first-launch')).toBeVisible()
  await page.goto('/studio')
  await expect(page).toHaveURL(/\/projects\?needProject=1/)
  await expect(page.getByTestId('project-needed')).toBeVisible()
})

test('create, edit, open, reload, switch: each project keeps its own context', async ({ page }) => {
  await fresh(page, 'en')
  await page.goto('/projects')
  await create(page, 'E2E Karrada', 'first project')
  await expect(page.getByTestId('project-open-tag')).toBeVisible()
  await expect(page.getByTestId('project-no-areas')).toBeVisible()
  await expect(page.getByTestId('shell-project-name')).toHaveText('E2E Karrada')
  await expect(page.getByTestId('shell-project')).not.toContainText('No project')

  await page.getByTestId('project-edit').click()
  await page.getByTestId('project-form-name').fill('E2E Karrada North')
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText('E2E Karrada North')
  await expect(page.getByTestId('project-activity')).toContainText('Changed')

  await page.reload()
  await expect(page.getByTestId('shell-project-name')).toHaveText('E2E Karrada North')

  await create(page, 'E2E Mansour')
  await expect(page.getByTestId('shell-project-name')).toHaveText('E2E Mansour')
  await page.getByTestId('project-search').fill('north')
  await expect(page.locator('[role=option]')).toHaveCount(1)
  await page.locator('[role=option]').first().click()
  await expect(page.getByTestId('project-title')).toHaveText('E2E Karrada North')
  await page.getByTestId('project-open').click()
  await expect(page.getByTestId('shell-project-name')).toHaveText('E2E Karrada North')

  // the Study Area screen works inside the open project: an empty project lists no area of any other project
  await page.goto('/study-area')
  await expect(page.getByTestId('no-areas')).toBeVisible()
})

for (const [lang, theme] of [['ar', 'dark'], ['en', 'dark'], ['ar', 'light']] as const) {
  test(`the register renders in ${lang} / ${theme}`, async ({ page }) => {
    await fresh(page, lang, theme)
    await page.goto('/projects')
    await expect(page.locator('html')).toHaveAttribute('dir', lang === 'ar' ? 'rtl' : 'ltr')
    await expect(page.getByTestId('project-new')).toBeVisible()
    await expect(page.getByTestId('project-search')).toBeVisible()
  })
}
