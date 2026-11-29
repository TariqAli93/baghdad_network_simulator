/// <reference lib="dom" />
// (page.evaluate callbacks run in the browser and use the DOM)
/**
 * Shared steps of the Studio's end-to-end specs in the Atlas Studio (Phase 7 gate B): the workflow rail's stages and
 * the results sheet's views replace the old panel tabs; the carrier is chosen on the legend; a point of the free map
 * is one that no sheet, card or mark covers.
 */
import { expect, type Locator, type Page } from '@playwright/test'

export type Stage = 'area' | 'stations' | 'carriers' | 'simulate' | 'results'

/** the stage's sheet open (choosing the current stage again would fold it) */
export async function openStage(page: Page, stage: Stage): Promise<void> {
  const step = page.getByTestId(`stage-${stage}`)
  const current = (await step.getAttribute('aria-current')) === 'step'
  const folded = await page.getByTestId('stage-sheet-pill').isVisible()
  if (!current || folded) await step.click()
  await expect(step).toHaveAttribute('aria-current', 'step')
  await expect(page.getByTestId('stage-sheet')).toBeVisible()
}

/** one of the results sheet's views (every carrier, CDF, by generation, notes, automatic planning, profile, run log) */
export async function resultsView(page: Page, view: 'carriers' | 'cdf' | 'generations' | 'notes' | 'autoplan' | 'profile' | 'log'): Promise<void> {
  if (await page.getByTestId('results-sheet-pill').isVisible()) await page.getByTestId('results-sheet-pill').click()
  await page.getByTestId('results-view').locator(`[data-value="${view}"]`).click()
}

/** the carrier shown on the map, chosen on the legend (opened when it is folded, as on small windows) */
export async function showCarrier(page: Page, carrier: string): Promise<void> {
  const pill = page.getByTestId('map-legend-pill')
  if (await pill.isVisible()) await pill.click()
  await page.getByTestId('carrier-switch').locator(`[data-value="${carrier}"]`).click()
}

/** an engineering field's input (EngField puts the test id on the input itself); typed values commit on blur */
export function field(page: Page | Locator, testId: string): Locator {
  return page.getByTestId(testId)
}

export async function setField(page: Page, testId: string, value: string): Promise<void> {
  const input = field(page, testId)
  await input.fill(value)
  await input.blur()
}

/** a point of the map that no sheet, card, label or mark covers (screen pixels), searched from the free map's start */
export async function freeMapPoint(page: Page): Promise<{ x: number; y: number }> {
  const p = await page.evaluate(() => {
    const canvas = document.querySelector('.studio-map canvas')
    if (!canvas) return null
    const r = canvas.getBoundingClientRect()
    const clear = (x: number, y: number) =>
      [[0, 0], [14, 0], [-14, 0], [0, 14], [0, -14]].every(([dx, dy]) => document.elementFromPoint(x + dx!, y + dy!) === canvas)
    for (let y = r.top + r.height * 0.3; y < r.bottom - 30; y += 17) for (let x = r.left + r.width * 0.25; x < r.right - 30; x += 23) if (clear(x, y)) return { x, y }
    return null
  })
  expect(p, 'a free point on the map').not.toBeNull()
  return p!
}
