import { expect, test, type Page } from '@playwright/test'

/**
 * Offline operation: with every request outside the studio's own origin refused, a project and a study area are
 * created (both local), every screen loads inside the open project, the Study Area and Studio maps draw (the local
 * basemap archive by HTTP range requests when one is prepared) and nothing tries to reach the internet. Projects is
 * the entry point (project-driven Task 04): without an open project the other screens redirect to it, so the test
 * opens one first. It writes a project and an area: run it only against a server on an empty BNS_WORKSPACE
 * (BNS_E2E_EMPTY_WORKSPACE=1), never against the user's studio.
 */
test.skip(process.env.BNS_E2E_EMPTY_WORKSPACE !== '1', 'writes a project: needs a studio on an empty BNS_WORKSPACE')

const SCREENS = ['/projects', '/study-area', '/studio', '/planning', '/analysis/comparison', '/analysis/validation', '/roadmap', '/reports']
const input = (page: Page, id: string) => page.getByTestId(id).locator('input').first()

test('the studio works with the internet cut off', async ({ page, baseURL }) => {
  test.setTimeout(120_000)
  const origin = new URL(baseURL ?? 'http://127.0.0.1:8600').origin
  const external: string[] = []
  const ranges: number[] = []
  await page.route('**/*', (route) => {
    const url = route.request().url()
    if (url.startsWith(origin) || url.startsWith('blob:') || url.startsWith('data:')) return route.continue()
    external.push(url)
    return route.abort('internetdisconnected')
  })
  page.on('response', (r) => {
    if (r.url().includes('/tiles/') && r.url().endsWith('.pmtiles')) ranges.push(r.status())
  })
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.addInitScript(() => {
    // once per tab: a later reload keeps the open project the interface saved
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' }))
      sessionStorage.setItem('seeded', '1')
    }
  })

  // a project and a study area, created without the internet (the area's building data is not needed here)
  const stamp = Date.now().toString(36)
  await page.goto('/projects')
  await page.getByTestId('project-new').click()
  await page.getByTestId('project-form-name').fill(`Offline ${stamp}`)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText(`Offline ${stamp}`)
  await page.getByTestId('project-add-area').click()
  await expect(page).toHaveURL(/\/study-area/)
  await expect(page.locator('canvas').first()).toBeVisible()
  await page.getByTestId('tab-draw').click()
  await input(page, 'num-lat').fill('33.328')
  await input(page, 'num-lon').fill('44.4085')
  await input(page, 'num-width').fill('500')
  await input(page, 'num-height').fill('500')
  await input(page, 'new-name').fill(`offline_${stamp}`)
  await page.getByTestId('create-area').click()
  await expect(page.getByTestId('snapshot-file')).toBeVisible()

  for (const path of SCREENS) {
    await page.goto(path)
    await expect(page.locator('main')).toBeVisible()
    await page.waitForLoadState('networkidle')
    await expect(page).not.toHaveURL(/needProject/)                            // no redirect: the project is open
    await expect(page.getByTestId('shell-project-name')).toHaveText(`Offline ${stamp}`)
  }
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible()
  await page.waitForLoadState('networkidle')
  expect(external, external.join('\n')).toEqual([])
  expect(errors, errors.join('\n')).toEqual([])
  // the basemap archive (when prepared) is read by range requests from the studio's own origin
  if (ranges.length) expect(ranges.every((s) => s === 206 || s === 304)).toBe(true)
})
