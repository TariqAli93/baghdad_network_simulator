import { readdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { type APIRequestContext } from '@playwright/test'
import { expect, test } from './fixtures'

/**
 * Phase 4 automatic planning of a Studio design, through the API the AutoPlan component uses (the component itself
 * is mounted in the Studio by the lead and covered by tests/unit/planning-autoplan.spec.ts): the status says whether
 * every trace is cached; a design whose traces are missing is refused with the count and nothing is traced; a plan of
 * cached stations returns the greedy selection and the stations to keep. The designs are the saved experiments of the
 * server under test, read from its folder and sent unsaved. Read-only.
 */
const here = dirname(fileURLToPath(import.meta.url))
// the experiments of the server under test (playwright.config.ts sets it to the seeded workspace's folder)
const EXPERIMENTS = process.env.BNS_EXPERIMENTS_DIR ?? resolve(here, '..', '..', '..', 'outputs', 'experiments')

async function token(request: APIRequestContext): Promise<string> {
  return ((await (await request.get('/api/v1/session')).json()) as { csrf_token: string }).csrf_token
}

type Config = Record<string, unknown> & { stations: Record<string, unknown>[] }

function savedDesigns(): Config[] {
  try {
    return readdirSync(EXPERIMENTS)
      .filter((f) => f.endsWith('.json'))
      .map((f) => JSON.parse(readFileSync(resolve(EXPERIMENTS, f), 'utf-8')) as Config)
      .filter((c) => Array.isArray(c.stations) && c.stations.length > 1)
  } catch {
    return []
  }
}

test('a design with missing traces is refused with the count; a cached one is planned', async ({ request }) => {
  test.setTimeout(120_000)
  const headers = { 'X-CSRF-Token': await token(request) }
  let config: Config | null = null
  let carrier: string | null = null
  for (const c of savedDesigns()) {
    for (const id of ['nr_3500', 'lte_1800', 'nr_28000', 'c6g_8000', 'c6g_15000']) {
      const r = await request.post('/api/v1/planning/auto/status', { headers, data: { config: c, carrier: id } })
      if (r.status() !== 200) break
      const s = (await r.json()) as { available: boolean; complete: boolean }
      if (s.available && s.complete) {
        config = c
        carrier = id
        break
      }
    }
    if (config) break
  }
  test.skip(!config, 'no saved experiment with two cached stations on one carrier')

  const status = (await (await request.post('/api/v1/planning/auto/status', { headers, data: { config, carrier } })).json()) as { baseline_target: number; jobs: number; missing: number }
  expect(status.missing).toBe(0)
  const r = await request.post('/api/v1/planning/auto', { headers, data: { config, carrier, target: status.baseline_target } })
  expect(r.status()).toBe(200)
  const plan = (await r.json()) as { selected: string[]; patch: Record<string, Record<string, boolean>>; method: string; label: string }
  expect(plan.method).toContain('not a minimum')
  expect(plan.label).toContain('not a saved run')
  // keeping the plan changes the planned carrier only: on exactly for the selected stations
  for (const [sid, carriers] of Object.entries(plan.patch)) expect(carriers).toEqual({ [carrier!]: plan.selected.includes(sid) })
  // applied to the design as it is now (an edit made since is kept)
  const edited: Config = { ...config!, notes: 'edited after the plan' }
  const applied = await request.post('/api/v1/planning/auto/apply', { headers, data: { config: edited, patch: plan.patch } })
  expect(applied.status()).toBe(200)
  const stations = ((await applied.json()) as { stations: { station_id: string }[] }).stations
  expect(stations.map((s) => s.station_id)).toEqual(config!.stations.map((s) => s.station_id))

  // the same design with one station of the planned carrier moved off its cached position: refused with the count,
  // nothing traced (a station with its own carriers that leave this one out has no trace on it: Task 10)
  type Own = { carrier_id: string; enabled: boolean }[] | null | undefined
  const onCarrier = (s: Config['stations'][number]) => (s.carriers as Own) == null || (s.carriers as Own)!.some((c) => c.carrier_id === carrier && c.enabled)
  const first = config!.stations.findIndex(onCarrier)
  expect(first, 'a station on the planned carrier').toBeGreaterThanOrEqual(0)
  const moved: Config = {
    ...config!,
    stations: config!.stations.map((s, i) => (i === first ? { ...s, mount: 'hypothetical', building_id: null, roof_height_m: null, height_category: null, meets_site_rule: null, x: Number(s.x) + 2.7, antenna_height_m: Number(s.antenna_height_m) + 1.3 } : s)),
  }
  const after = (await (await request.post('/api/v1/planning/auto/status', { headers, data: { config: moved, carrier } })).json()) as { missing: number; complete: boolean }
  expect(after.complete).toBe(false)
  const refused = await request.post('/api/v1/planning/auto', { headers, data: { config: moved, carrier, target: status.baseline_target } })
  expect(refused.status()).toBe(409)
  const err = (await refused.json()) as { error: { code: string; details: { missing: number } } }
  expect(err.error.code).toBe('traces_missing')
  expect(err.error.details.missing).toBe(after.missing)
})
