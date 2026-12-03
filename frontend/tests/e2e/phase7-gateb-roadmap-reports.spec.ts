import { type Page } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 7 gate B: 6G Roadmap and Reports & Export in Atlas (docs/web-studio/phase7-gateb-roadmap-reports.md). Read
 * only: nothing is saved or exported. The report preview is the backend's document unchanged (its text equals the
 * served report's), only restyled; the views, the contents and the stage list work from the keyboard; no sheet of
 * either screen scrolls sideways at 1366 × 768; no request answers 500.
 */
async function open(page: Page, path: string, lang: 'ar' | 'en'): Promise<string[]> {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(String(e)))
  page.on('response', (r) => r.status() >= 500 && problems.push(`${r.status()} ${r.url()}`))
  await page.addInitScript((l) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ ...JSON.parse(localStorage.getItem('bns-studio.ui.v1') ?? '{}'), lang: l })), lang)
  await page.goto(path)
  return problems
}

/** every sheet of the Folio fits its width (nothing scrolls sideways) */
async function noSidewaysScroll(page: Page): Promise<void> {
  const over = await page.evaluate(() =>
    Array.from(document.querySelectorAll('[data-pane]'))
      .flatMap((el) => [el, ...Array.from(el.querySelectorAll(':scope > *'))])
      .filter((el) => el.scrollWidth > el.clientWidth + 1)
      .map((el) => `${(el as HTMLElement).dataset.pane ?? el.className}: ${el.scrollWidth} > ${el.clientWidth}`),
  )
  expect(over).toEqual([])
}

for (const lang of ['ar', 'en'] as const) {
  test(`Roadmap reads as a document, stages by keyboard (${lang})`, async ({ page }) => {
    const problems = await open(page, '/roadmap', lang)
    const tabs = page.getByTestId('roadmap-stages').getByRole('tab')
    await expect(tabs).toHaveCount(4, { timeout: 20_000 })
    await expect(tabs.first()).toHaveAttribute('aria-selected', 'true')
    // every verified item cites registry entries; the page holds the stage's items in their kinds
    const verified = page.locator('[data-testid="roadmap-item"][data-kind="verified"]')
    expect(await verified.count()).toBeGreaterThan(0)
    for (const item of await verified.all()) expect(await item.locator('bdi[title="docs/references.md"]').count()).toBeGreaterThan(0)
    await expect(page.getByTestId('roadmap-candidate-note')).toContainText('WRC-27')
    // keyboard: Down, End, Home move the selection and the focus
    await tabs.first().focus()
    await page.keyboard.press('ArrowDown')
    await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true')
    await expect(tabs.nth(1)).toBeFocused()
    await page.keyboard.press('End')
    await expect(tabs.nth(3)).toHaveAttribute('aria-selected', 'true')
    await page.keyboard.press('Home')
    await expect(tabs.nth(0)).toHaveAttribute('aria-selected', 'true')
    // the pager at the end of a stage
    await page.getByTestId('roadmap-next').click()
    await expect(tabs.nth(1)).toHaveAttribute('aria-selected', 'true')
    await expect(page.locator('#rm-stage-panel')).toHaveAttribute('data-stage', 'spectrum')
    const band = page.locator('[data-testid="roadmap-result"][data-metric="band_comparison"]')
    await expect(band).toBeVisible()
    // the recorded mapped rate stands beside every Shannon rate (never instead), when the evidence run is shown
    await expect(band.locator('table, [data-state="empty"], [data-state="error"]').first()).toBeVisible({ timeout: 20_000 })
    if (await band.locator('table').count()) {
      expect(await band.getByTestId('roadmap-mapped').count()).toBe(await band.locator('tbody tr').count())
    }
    await expect(page.getByTestId('student-notes')).toBeVisible()
    await expect(page.getByTestId('site-reuse')).toBeVisible()
    await page.setViewportSize({ width: 1366, height: 768 })
    await noSidewaysScroll(page)
    expect(problems, problems.join('\n')).toEqual([])
  })

  test(`Reports: the report is the backend's document, restyled; views and contents (${lang})`, async ({ page, request }) => {
    const problems = await open(page, '/reports', lang)
    const preview = page.getByTestId('report-preview')
    await expect(preview).toHaveAttribute('data-state', 'ready', { timeout: 30_000 })
    const frame = page.frameLocator('[data-testid="report-preview"] iframe')
    // Atlas's stylesheet is added after the report's own; the report's text is the served report's, unchanged
    await expect(frame.locator('style#bns-atlas-report')).toHaveCount(1)
    const src = await page.locator('[data-testid="report-preview"] iframe').getAttribute('src')
    const served = await (await request.get(src!)).text()
    const shown = await frame.locator('body').evaluate((b) => b.innerHTML)
    const parsed = await page.evaluate((html) => new DOMParser().parseFromString(html, 'text/html').body.innerHTML, served)
    expect(shown).toBe(parsed)
    // the contents jump to a section and mark it
    const contents = page.getByTestId('report-contents').locator('button')
    expect(await contents.count()).toBeGreaterThan(3)
    await contents.nth(2).click()
    await expect(contents.nth(2)).toHaveAttribute('aria-current', 'location')
    // the sections every report holds: a list, no inputs (F12)
    await expect(page.getByTestId('report-sections').locator('li')).toHaveCount(11)
    await expect(page.getByTestId('report-sections').locator('input')).toHaveCount(0)
    // views from the keyboard: the segmented control in the toolbar
    const views = page.getByTestId('reports-view')
    await views.locator('[aria-checked="true"]').focus()
    await page.keyboard.press(lang === 'ar' ? 'ArrowLeft' : 'ArrowRight')
    await expect(page.getByTestId('export-panel')).toBeVisible()
    await expect(page.getByTestId('recorded-files')).toBeVisible()
    await page.keyboard.press('End')
    await expect(page.getByTestId('parameters-section')).toBeVisible()
    await expect(page.getByTestId('radio-scenarios')).toContainText('dBm')
    await page.setViewportSize({ width: 1366, height: 768 })
    await noSidewaysScroll(page)
    expect(problems, problems.join('\n')).toEqual([])
  })
}

test('an invalidated run says so beside its report', async ({ page, request }) => {
  const runs = (await (await request.get('/api/v1/runs')).json()) as { run_id: string; invalid: boolean; kind: string }[]
  const invalid = runs.find((r) => r.invalid && ['single_site', 'multi_site', 'site_plan'].includes(r.kind))
  test.skip(!invalid, 'no invalidated run on this server')
  await open(page, '/reports', 'en')
  await page.getByRole('button', { name: /^Run/ }).first().click()
  // the invalidated runs are listed last, below the menu's fold
  await page.locator('.v-list-item', { hasText: 'Invalidated' }).first().evaluate((el) => (el as HTMLElement).click())
  await expect(page.getByTestId('run-invalid')).toBeVisible()
  await expect(page.getByTestId('report-preview')).toHaveAttribute('data-state', 'ready', { timeout: 30_000 })
})

test('the figure resolution says why it is unavailable for SVG', async ({ page }) => {
  await open(page, '/reports', 'en')
  await page.getByTestId('reports-view').locator('[data-value="export"]').click()
  const dpi = page.getByTestId('figure-dpi')
  await expect(dpi).toBeDisabled()
  await expect(page.getByTestId('export-panel')).toContainText('SVG keeps the figure as vectors and text')
  await page.getByTestId('figure-format').locator('[data-value="png"]').click()
  await expect(dpi).toBeEnabled()
  await expect(dpi).toHaveValue('300')
})
