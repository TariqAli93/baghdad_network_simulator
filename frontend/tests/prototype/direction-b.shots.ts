/**
 * Phase 7 gate A, Direction B ("Atlas"): every shot of the contract's table (docs/web-studio/phase7-prototypes.md) from
 * the real prototype on real data, at native resolution, into docs/web-studio/phase7/b/.
 *
 *   BNS_STUDIO_URL=http://127.0.0.1:<port> pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts direction-b
 *
 * Run it against a server with a temporary database (never the studio someone is using). Nothing is saved or simulated:
 * the shots open, select, inspect, fold and turn on the approximate preview. The one edit (the stale result) stays in
 * the working copy; its autosaved draft is deleted afterwards. The run ids are this computer's saved runs (2026-11-29).
 */
import { expect, test, type Page } from '@playwright/test'

import { prefer, settle, shot as save, type Lang, type Theme } from './shots'

const DEMO = 'demo-research-baseline-network'
const DEMO_RUN = 'multi_site-tahrir_bab_al_sharqi_study-synthetic_urban_low-seed42+fp_3d_globfp-standard-4sites-ws-20261129T024922Z'
const MIXED = 'exp-20261127T200551-acceptance-mixed-generation-netw-43a0'
const VARIANT = 'exp-20261127T201127-acceptance-variant-bs-02-on-3-55-6662'
const CUSTOM_CARRIER = 'nr_3500.f3550b100'
const EMPTY = 'exp-20261129T061540-new-experiment-7ad7'
/** the experiment the save-conflict shot writes to (on this temporary server only) */
const CONFLICT = 'exp-20261127T191941-new-experiment-0ffe'

/** Atlas's own workspace state (sheets, sizes), as its layout store keeps it (src/prototypes/b/studio/layout.ts) */
interface Layout {
  stage?: 'area' | 'stations' | 'carriers' | 'simulate' | 'results'
  stageOpen?: boolean
  stageWidth?: number
  resultsOpen?: boolean
  resultsHeight?: number
  legendOpen?: boolean
  cardPinned?: boolean
  resultsView?: 'carriers' | 'cdf' | 'generations' | 'notes' | 'log'
}

async function open(page: Page, lang: Lang, theme: Theme, query: Record<string, string>, layout: Layout = {}): Promise<void> {
  await prefer(page, lang, theme)
  await page.addInitScript((l) => localStorage.setItem('bns-proto-b.layout.v1', JSON.stringify(l)), layout)
  await page.goto(`/prototype/b?${new URLSearchParams(query).toString()}`)
  await expect(page.getByTestId('b-studio')).toBeVisible({ timeout: 30_000 })
  // the experiment has loaded when its stations are on the map
  await expect(page.locator('.b-stn').first()).toBeAttached({ timeout: 60_000 })
}

/**
 * Every action of the stage toolbar lies inside the toolbar (nothing clipped at either end, in both reading
 * directions), and nothing in the row overflows unseen: a row that does not fit must scroll, never hide.
 */
async function toolbarIntact(page: Page): Promise<void> {
  const r = await page.getByTestId('b-stage-toolbar').evaluate((bar) => {
    const box = bar.getBoundingClientRect()
    const items = [...bar.children].filter((c) => (c as HTMLElement).offsetWidth > 0).map((c) => c.getBoundingClientRect())
    const scrolled = bar.scrollLeft !== 0
    const overflow = bar.scrollWidth > bar.clientWidth
    const outside = items.filter((b) => b.left < box.left - 0.5 || b.right > box.right + 0.5).length
    return { scrolled, overflow, outside }
  })
  expect(r, 'stage toolbar: no item outside the row, no scroll offset, no overflow').toEqual({ scrolled: false, overflow: false, outside: 0 })
}

/**
 * A shot after the page has painted completely: fonts loaded, two animation frames, and one discarded capture (the
 * first capture of a cold browser once caught a half-painted command sheet: ar-light-overview, 2026-11-29).
 */
async function shot(page: Page, direction: 'b', name: string): Promise<string> {
  if (await page.getByTestId('b-stage-toolbar').count()) await toolbarIntact(page)
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
  })
  await page.screenshot({ animations: 'disabled' })
  await page.waitForTimeout(300)
  return save(page, direction, name)
}

/**
 * Every map mark (station dots, the bearing handle) is drawn on its own point: MapLibre places a marker with a
 * translate(x px, y px) relative to the map container and centres it there (anchor centre), so the drawn centre must
 * equal container origin + translate within 1 px. (Review finding M1: a rule that made the marks position: relative
 * stacked them in normal flow, 16 px further down per marker.)
 */
async function marksOnTheirPoints(page: Page): Promise<void> {
  const off = await page.locator('.b-map').evaluate((root) => {
    const box = root.querySelector('.maplibregl-map')!.getBoundingClientRect()
    return [...root.querySelectorAll<HTMLElement>('.maplibregl-marker')].flatMap((m) => {
      const t = /translate\(\s*(-?[\d.]+)px,\s*(-?[\d.]+)px\)/.exec(m.style.transform)
      if (!t) return []
      const r = m.getBoundingClientRect()
      const dx = r.left + r.width / 2 - (box.left + Number(t[1]))
      const dy = r.top + r.height / 2 - (box.top + Number(t[2]))
      return [{ mark: m.dataset.station ?? m.className.split(' ').find((c) => c.startsWith('b-')) ?? '?', d: Math.hypot(dx, dy) }]
    })
  })
  expect(off.length, 'map marks found').toBeGreaterThan(0)
  for (const m of off) expect(m.d, `${m.mark} drawn ${m.d.toFixed(1)} px from its point`).toBeLessThanOrEqual(1)
}

/** the result layer has drawn (the legend names a scale) and every request has finished */
async function mapReady(page: Page): Promise<void> {
  await expect(page.locator('[data-testid="b-result-state"], [data-testid="b-preview-badge"]').first()).toBeVisible({ timeout: 60_000 })
  await settle(page, 2500)
  await marksOnTheirPoints(page)
}

const full: Layout = { stage: 'stations', stageOpen: true, resultsOpen: true, resultsHeight: 300, legendOpen: true, cardPinned: false, resultsView: 'carriers' }

test.describe.configure({ mode: 'serial' })

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light'], ['en', 'dark']] as const) {
  test(`overview ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: DEMO }, full)
    await mapReady(page)
    await expect(page.getByTestId('b-result-state')).toHaveAttribute('data-kind', 'current', { timeout: 60_000 })
    await shot(page, 'b', `${lang}-${theme}-overview`)
  })
}

for (const [lang, theme, more] of [['ar', 'light', false], ['ar', 'dark', true], ['en', 'light', true]] as const) {
  test(`inspector ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: DEMO, select: 'S3' }, full)
    await expect(page.getByTestId('b-station-card')).toBeVisible()
    if (more) await page.getByTestId('b-card-more').click()
    await mapReady(page)
    await shot(page, 'b', `${lang}-${theme}-inspector`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'dark']] as const) {
  test(`mixed generation ${lang}-${theme}`, async ({ page }) => {
    // BS-04 transmits on four carriers with its own powers; BS-01, BS-02 and BS-03 on one each (explicit carriers)
    await open(page, lang, theme, { experiment: MIXED, select: 'BS-04' }, { ...full, resultsView: 'generations' })
    await expect(page.getByTestId('b-station-card')).toBeVisible()
    await page.getByTestId('b-card-more').click()
    await page.getByTestId('b-carrier-switch').locator('[data-value="nr_3500"]').click()
    await mapReady(page)
    await shot(page, 'b', `${lang}-${theme}-mixed-generation`)
  })
}

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`expanded carrier ${lang}-${theme}`, async ({ page }) => {
    await open(page, lang, theme, { experiment: VARIANT, stage: 'carriers' }, { ...full, stage: 'carriers', stageWidth: 420 })
    await page.getByTestId(`b-carrier-expand-${CUSTOM_CARRIER}`).click()
    await expect(page.getByTestId(`b-carrier-props-${CUSTOM_CARRIER}`)).toBeVisible()
    // the custom carrier is shown on the map too
    await page.getByTestId('b-carrier-switch').locator(`[data-value="${CUSTOM_CARRIER}"]`).click()
    await mapReady(page)
    await shot(page, 'b', `${lang}-${theme}-carrier`)
  })
}

const results: Layout = { ...full, stage: 'results', resultsHeight: 600 }
for (const [lang, theme, view, run] of [
  ['ar', 'light', 'cdf', true],
  ['ar', 'dark', 'notes', false],
  ['en', 'light', 'carriers', true],
  ['en', 'light', 'cdf', true],
] as const) {
  test(`results ${lang}-${theme} ${view}`, async ({ page }) => {
    await open(page, lang, theme, run ? { experiment: DEMO, run: DEMO_RUN } : { experiment: DEMO }, { ...results, resultsView: view })
    await expect(page.getByTestId('b-results')).toBeVisible()
    await expect(page.getByTestId('b-key-figures')).toBeVisible({ timeout: 60_000 })
    if (view === 'cdf') await expect(page.getByTestId('b-cdf').locator('svg').first()).toBeVisible({ timeout: 60_000 })
    await mapReady(page)
    const extra = lang === 'en' && view === 'cdf' ? '-cdf' : ''
    await shot(page, 'b', `${lang}-${theme}-results${extra}`)
  })
}

test('panels expanded ar-light', async ({ page }) => {
  await open(page, 'ar', 'light', { experiment: DEMO, select: 'S1' }, { ...full, cardPinned: true })
  await expect(page.getByTestId('b-station-card')).toBeVisible()
  await mapReady(page)
  await shot(page, 'b', 'ar-light-expanded')
})

for (const theme of ['light', 'dark'] as const) {
  test(`panels collapsed ar-${theme}`, async ({ page }) => {
    await open(page, 'ar', theme, { experiment: DEMO }, { ...full, stageOpen: false, resultsOpen: false, legendOpen: false })
    await expect(page.getByTestId('b-stage-sheet-pill')).toBeVisible()
    await expect(page.getByTestId('b-results-pill')).toBeVisible()
    await expect(page.getByTestId('b-legend-pill')).toBeVisible()
    await mapReady(page)
    await shot(page, 'b', `ar-${theme}-collapsed`)
  })
}

test('empty network ar-light', async ({ page }) => {
  // an experiment of the study area without stations: the empty state says what to do next
  await prefer(page, 'ar', 'light')
  await page.addInitScript((l) => localStorage.setItem('bns-proto-b.layout.v1', JSON.stringify(l)), full)
  await page.goto(`/prototype/b?${new URLSearchParams({ experiment: EMPTY }).toString()}`)
  await expect(page.getByTestId('b-stations-sheet').locator('[data-state="empty"]')).toBeVisible({ timeout: 60_000 })
  await settle(page, 2500)
  await shot(page, 'b', 'ar-light-empty')
})

test('approximate preview (not ray-traced) ar-light', async ({ page }) => {
  await open(page, 'ar', 'light', { experiment: DEMO }, full)
  await page.getByTestId('b-preview').click()
  await expect(page.getByTestId('b-preview-badge')).toBeVisible()
  await mapReady(page)
  await shot(page, 'b', 'ar-light-preview')
})

for (const [lang, theme] of [['ar', 'light'], ['ar', 'dark'], ['en', 'light']] as const) {
  test(`design system ${lang}-${theme}`, async ({ page }) => {
    await prefer(page, lang, theme)
    await page.goto('/prototype/b/system')
    await expect(page.getByTestId('b-system')).toBeVisible({ timeout: 30_000 })
    await settle(page, 2000)
    // the whole overview at native resolution: the viewport grows to the page's height
    const height = await page.getByTestId('b-system').evaluate((el) => el.scrollHeight)
    await page.setViewportSize({ width: 1920, height: Math.min(height, 12000) })
    await settle(page, 1500)
    await shot(page, 'b', `${lang}-${theme}-system`)
  })
}

test.describe('density 1366 × 768', () => {
  test.use({ viewport: { width: 1366, height: 768 } })
  const small: Layout = { stage: 'stations', stageOpen: true, resultsOpen: true, resultsHeight: 232, legendOpen: false, cardPinned: false, resultsView: 'carriers' }

  test('overview ar-light', async ({ page }) => {
    await open(page, 'ar', 'light', { experiment: DEMO }, small)
    await mapReady(page)
    await shot(page, 'b', 'ar-light-1366-overview')
  })

  for (const lang of ['ar', 'en'] as const) {
    test(`every stage's toolbar fits ${lang}`, async ({ page }) => {
      // no shot: the row of each stage keeps every action inside it (or would scroll, never hide)
      await open(page, lang, 'light', { experiment: DEMO, run: DEMO_RUN }, small)
      for (const stage of ['area', 'stations', 'carriers', 'simulate', 'results'] as const) {
        await page.locator(`[data-stage="${stage}"]`).click()
        await expect(page.getByTestId('b-stage-toolbar')).toHaveAttribute('data-stage', stage)
        await toolbarIntact(page)
      }
    })
  }

  test('inspector en-dark', async ({ page }) => {
    await open(page, 'en', 'dark', { experiment: DEMO, select: 'S3' }, small)
    await expect(page.getByTestId('b-station-card')).toBeVisible()
    await mapReady(page)
    await shot(page, 'b', 'en-dark-1366-inspector')
  })
})

test('stale result after an edit en-light (draft removed afterwards)', async ({ page }) => {
  await open(page, 'en', 'light', { experiment: DEMO, select: 'S2' }, full)
  await expect(page.getByTestId('b-station-card')).toBeVisible()
  await mapReady(page)
  // one edit of the working copy: S2's downtilt; the evaluation of the edited design needs traces that are not cached
  await page.getByTestId('b-card-more').click()
  const tilt = page.getByTestId('b-station-downtilt_deg')
  await tilt.fill('8')
  await tilt.press('Enter')
  await expect(page.getByTestId('b-result-state')).toHaveAttribute('data-kind', /stale|not_simulated/, { timeout: 60_000 })
  await settle(page, 2500)
  await shot(page, 'b', 'en-light-stale')
  // nothing is kept: undo the edit and delete the autosaved draft of this temporary server
  await page.keyboard.press('Control+z')
  await page.evaluate(async (id) => {
    const session = (await (await fetch('/api/v1/session')).json()) as { csrf_token: string }
    await fetch(`/api/v1/experiments/${encodeURIComponent(id)}/draft`, { method: 'DELETE', headers: { 'X-CSRF-Token': session.csrf_token } })
  }, DEMO)
})

test('focus order: the command sheet first en-light', async ({ page }) => {
  await open(page, 'en', 'light', { experiment: DEMO }, full)
  await page.locator('body').focus()
  // the first stops are the experiment switcher and the stage rail, before the map and its marks
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('b-experiment')).toBeFocused()
  const order: string[] = []
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press('Tab')
    order.push(await page.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset.stage ?? document.activeElement?.className ?? ''))
  }
  expect(order.indexOf('area')).toBeGreaterThanOrEqual(0)
  expect(order.indexOf('area')).toBeLessThan(order.findIndex((c) => c.includes('b-stn')) === -1 ? 99 : order.findIndex((c) => c.includes('b-stn')))
})

test('save conflict: saved elsewhere, then Ctrl+S en-light (this temporary server only)', async ({ page }) => {
  await open(page, 'en', 'light', { experiment: CONFLICT }, full)
  await mapReady(page)
  // the working copy: one edit in this tab
  await page.locator('.b-stn').first().click()
  await page.getByTestId('b-card-more').click()
  const tilt = page.getByTestId('b-station-downtilt_deg')
  await tilt.fill('7')
  await tilt.press('Enter')
  await expect(page.getByTestId('b-dirty')).toHaveAttribute('data-dirty', 'true')
  // another tab saves the same experiment (a different note), with the version this tab started from
  const saved = await page.evaluate(async (id) => {
    const session = (await (await fetch('/api/v1/session')).json()) as { csrf_token: string }
    const d = (await (await fetch(`/api/v1/experiments/${encodeURIComponent(id)}`)).json()) as { config: Record<string, unknown>; sha256: string }
    const config = { ...d.config, notes: `saved in another tab ${new Date().toISOString()}` }
    const r = await fetch(`/api/v1/experiments/${encodeURIComponent(id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token },
      body: JSON.stringify({ config, base_modified_utc: d.config.modified_utc, base_sha256: d.sha256 }),
    })
    return r.status
  }, CONFLICT)
  expect(saved).toBe(200)
  // this tab saves: the server answers 409 and the conflict dialog offers both versions
  await page.keyboard.press('Control+s')
  const dialog = page.getByTestId('b-conflict-dialog')
  await expect(dialog).toBeVisible({ timeout: 30_000 })
  await expect(dialog.getByTestId('b-conflict-reload')).toBeVisible()
  await expect(dialog.getByTestId('b-conflict-keep')).toBeVisible()
  await settle(page, 800)
  await save(page, 'b', 'en-light-conflict')
  // nothing is overwritten: their version is reloaded, the copy is clean again
  await dialog.getByTestId('b-conflict-reload').click()
  await expect(dialog).toBeHidden()
  await expect(page.getByTestId('b-dirty')).toHaveAttribute('data-dirty', 'false')
})

