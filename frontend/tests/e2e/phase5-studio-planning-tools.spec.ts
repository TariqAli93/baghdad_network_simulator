import { expect, test, type Page } from '@playwright/test'

import { freeMapPoint, openStage, showCarrier } from './studio-helpers'

/**
 * Phase 5, Studio: the Planning screen's tools mounted in the Studio. "Distribute stations" (U5) on the demonstration
 * design for one carrier: a suggestion drawn as a labelled preview on the map (never as stations), added as ONE edit
 * that a single undo removes. The line-of-sight profile (A11) from a station to a point clicked on the map: the chart
 * and the clearance verdict. Against a studio server with its own data folder and a temporary experiments folder
 * holding a copy of the demonstration experiment. Nothing is saved, traced or simulated.
 */
async function openDemo(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: 'en' }))
    sessionStorage.setItem('bns-studio.experiment', 'demo-research-baseline-network')
  })
  await page.goto('/studio')
  await expect(page.locator('.studio-map canvas')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false', { timeout: 20_000 })
}

test('distribute stations for one carrier: a labelled preview, added as one edit, one undo removes it', async ({ page }) => {
  test.setTimeout(120_000)
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  await openDemo(page)
  await showCarrier(page, 'nr_28000')                                       // the 28 GHz carrier
  await openStage(page, 'stations')
  const list = page.getByTestId('station-list')
  await expect(list.locator('[data-station="S1"]')).toBeVisible()        // the demonstration's stations are listed
  const before = await list.locator('[data-station]').count()

  await page.getByTestId('distribute-open').click()
  const panel = page.getByTestId('studio-distribute')
  const answered = page.waitForResponse((r) => r.url().endsWith('/api/v1/planning/distribute'))
  await panel.getByTestId('distribute-run').click()
  expect((await answered).status()).toBe(200)
  await expect(panel.getByTestId('distribute-result')).toBeVisible()
  // the suggestion is a preview layer with its own label, not stations
  const legend = page.getByTestId('plan-preview-legend')
  await expect(legend).toBeVisible()
  await expect(legend).toContainText('not stations')
  await expect(list.locator('[data-station]')).toHaveCount(before)
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')

  const add = panel.getByTestId('distribute-add')
  await expect(add).toBeEnabled()
  await add.click()
  await expect(page.getByTestId('distribute-done')).toContainText('one undoable edit')
  const after = await list.locator('[data-station]').count()
  expect(after).toBeGreaterThan(before)
  await expect(legend).toBeHidden()                                        // the preview is cleared on add
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'true')

  await page.locator('body').click({ position: { x: 5, y: 5 } })
  await page.keyboard.press('Control+z')
  await expect(list.locator('[data-station]')).toHaveCount(before)         // one undo removes every added station
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  expect(errors).toEqual([])
})

test('the line-of-sight profile from a station to a point clicked on the map: chart and clearance verdict', async ({ page }) => {
  test.setTimeout(120_000)
  await openDemo(page)
  await openStage(page, 'stations')
  await page.getByTestId('station-list').locator('[data-station="S1"]').click()
  await page.getByTestId('station-profile').click()
  await expect(page.getByTestId('profile-pick-hint')).toContainText('S1')
  await expect(page.getByTestId('station-profile-picking')).toBeVisible()

  // a point of the free map, away from the station marker, the sheets and the station's card
  const at = await freeMapPoint(page)
  const answered = page.waitForResponse((r) => r.url().endsWith('/api/v1/planning/profile'))
  await page.mouse.click(at.x, at.y)
  expect((await answered).status()).toBe(200)
  await expect(page.getByTestId('profile-pick-hint')).toBeHidden()
  const drawer = page.getByTestId('studio-profile')
  await expect(drawer).toBeVisible()
  await expect(drawer).toContainText('flat ground')
  const profile = drawer.getByTestId('los-profile')
  await expect(profile).not.toHaveAttribute('data-verdict', 'none', { timeout: 30_000 })
  expect(['clear', 'fresnel', 'blocked']).toContain(await profile.getAttribute('data-verdict'))
  await expect(profile.getByTestId('los-profile-verdict')).toBeVisible()
  await expect(profile.locator('svg, canvas').first()).toBeVisible()
  // the station stays selected; closing the profile clears the picked point
  await expect(page.getByTestId('station-editor')).toBeVisible()
  await drawer.getByTestId('profile-close').click()
  await expect(drawer.getByTestId('los-profile')).toHaveCount(0)
})


test('objective planning is a Studio-wide action, not a station source', async ({ page }) => {
  await openDemo(page)
  await openStage(page, 'stations')
  const launch = page.getByTestId('objective-planner-open')
  await expect(page.getByTestId('station-sources').getByTestId('objective-planner-open')).toHaveCount(0)
  await expect(page.getByTestId('command-sheet').getByTestId('objective-planner-open')).toBeVisible()
  await expect(launch).toHaveCount(1)
  await openStage(page, 'carriers')
  await launch.click()
  await expect(page.getByTestId('objective-planner-dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('objective-planner-dialog')).toBeHidden()
  await expect(page.getByTestId('dirty-state')).toHaveAttribute('data-dirty', 'false')
  await page.goto('/planning')
  await page.getByTestId('plan-run').click()
  await expect(page).toHaveURL(/\/studio(?:\?|$)/)
  await expect(page.getByTestId('objective-planner-dialog')).toBeVisible()
})
