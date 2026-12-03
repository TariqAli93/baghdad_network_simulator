import { expect, test } from '@playwright/test'

/**
 * The explicitly enabled online world map of the Study Area screen (OpenFreeMap vector tiles, allowed by the content
 * security policy): its TileJSON and tiles load, the map keeps drawing, no request is refused by the policy, and
 * switching back returns to the offline basemap without further requests to the tile host. Needs the internet and
 * writes a project: opt-in (BNS_E2E_ONLINE=1) against a server on an empty BNS_WORKSPACE.
 */
test.skip(process.env.BNS_E2E_ONLINE !== '1', 'needs the internet and a studio on an empty BNS_WORKSPACE')

test('the online world map loads its tiles and switches back to offline', async ({ page }) => {
  test.setTimeout(120_000)
  const tiles: number[] = []
  const errors: string[] = []
  page.on('response', (r) => {
    if (r.url().startsWith('https://tiles.openfreemap.org/')) tiles.push(r.status())
  })
  page.on('console', (m) => {
    if (m.type() === 'error' && /Content Security Policy|Refused to connect/i.test(m.text())) errors.push(m.text())
  })
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.addInitScript(() => {
    if (!sessionStorage.getItem('seeded')) {
      localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' }))
      sessionStorage.setItem('seeded', '1')
    }
  })
  const stamp = Date.now().toString(36)
  await page.goto('/projects')
  await page.getByTestId('project-new').click()
  await page.getByTestId('project-form-name').fill(`Online map ${stamp}`)
  await page.getByTestId('project-form-submit').click()
  await expect(page.getByTestId('project-title')).toHaveText(`Online map ${stamp}`)
  await page.getByTestId('project-add-area').click()
  await expect(page).toHaveURL(/\/study-area/)

  const toggle = page.getByTestId('world-map-toggle')
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')           // offline is the default
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(() => tiles.filter((s) => s === 200).length, { timeout: 60_000 }).toBeGreaterThan(1)
  await expect(page.locator('canvas').first()).toBeVisible()
  expect(tiles.every((s) => s === 200 || s === 204 || s === 304), tiles.join(',')).toBe(true)

  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-pressed', 'false')
  await page.waitForLoadState('networkidle')
  const before = tiles.length
  await page.mouse.wheel(0, -300)                                          // a zoom draws offline tiles only
  await page.waitForTimeout(1500)
  expect(tiles.length).toBe(before)
  expect(errors, errors.join('\n')).toEqual([])
})
