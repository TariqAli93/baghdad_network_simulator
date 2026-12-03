import { tmpdir } from 'node:os'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import { defineConfig, type PlaywrightTestConfig } from '@playwright/test'

/**
 * End-to-end checks against the studio served by the backend (production build: run `pnpm build` first). Uses the
 * installed Chrome (no browser download).
 *
 * Default: isolated, deterministic workspaces. Playwright starts one studio per workspace kind
 * (backend/tools/e2e_server.py) under BNS_E2E_BASE (default <temp>/bns-e2e), never on the user's data:
 *   seeded    the committed research data (study district project, pinned experiments, committed runs and traces)
 *   work      empty at first; the workflow specs create projects, areas and runs there (reused between runs)
 *   pristine  empty at every start (first-launch specs)
 *   phase4 / phase5 / temp   the temporary repository roots of the Phase 4, Phase 5 and Study Area write specs
 * Workspaces are kept between runs (a second run meets cached traces and earlier projects); BNS_E2E_FRESH=1 starts
 * every one from nothing. BNS_E2E_ONLINE=0 skips the one spec that needs the internet (the online world map).
 *
 * BNS_STUDIO_URL=<url>: the former mode, every spec against that one running studio (no server is started).
 */
const here = dirname(fileURLToPath(import.meta.url))
const repo = resolve(here, '..')
const live = process.env.BNS_STUDIO_URL

const shared: PlaywrightTestConfig = {
  testDir: 'tests/e2e',
  timeout: 60_000,
  retries: 0,
  // one worker: specs of one workspace share its server, database and experiments folder (stateful integration
  // tests); parallel files raced on that shared state (Phase 4: a deleted row checked while another file wrote)
  workers: 1,
  reporter: [['list']],
  // actionTimeout: a click or fill on a control that is not there fails in 30 s, not after the spec's whole budget
  use: { channel: 'chrome', viewport: { width: 1366, height: 768 }, screenshot: 'only-on-failure', actionTimeout: 30_000 },
}

const base = process.env.BNS_E2E_BASE ?? resolve(tmpdir(), 'bns-e2e')
const fresh = process.env.BNS_E2E_FRESH === '1'
const KINDS = { pristine: 8671, lifecycle: 8672, work: 8673, seeded: 8674, phase4: 8675, phase5: 8676, temp: 8677 } as const
type Kind = keyof typeof KINDS
const url = (k: Kind) => `http://127.0.0.1:${KINDS[k]}`
const folder = (k: Kind) => resolve(base, k)

function server(kind: Kind) {
  const tool = kind === 'lifecycle' ? 'pristine' : kind
  const args = ['run', 'python', 'backend/tools/e2e_server.py', '--kind', tool, '--base', `"${folder(kind)}"`, '--port', String(KINDS[kind])]
  return {
    command: `uv ${[...args, ...(fresh ? ['--fresh'] : [])].join(' ')}`,
    cwd: repo,
    url: `${url(kind)}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 10 * 60_000, // the first start of `seeded` copies the research data and imports it
    stdout: 'ignore' as const,
    stderr: 'pipe' as const,
  }
}

if (!live) {
  // what the specs read about their servers (the workers load this file too, so they see the same values)
  Object.assign(process.env, {
    BNS_E2E_EMPTY_WORKSPACE: '1',
    BNS_E2E_TINY: resolve(folder('work'), 'fixtures', 'tiny.json'),
    BNS_E2E_ONLINE: process.env.BNS_E2E_ONLINE ?? '1',
    BNS_E2E_REAL_RUN: process.env.BNS_E2E_REAL_RUN ?? '1',
    BNS_GATE_OUT: resolve(folder('seeded'), 'phase3-gate'),
    BNS_EXPERIMENTS_DIR: resolve(folder('seeded'), 'workspace', 'experiments'),
    BNS_E2E_PHASE4_ROOT: resolve(folder('phase4'), 'repo'),
    BNS_E2E_PHASE5_ROOT: resolve(folder('phase5'), 'repo'),
    BNS_E2E_FIXTURES: resolve(folder('temp'), 'fixtures'),
    BNS_E2E_TEMP_URL: url('temp'),
    BNS_E2E_PHASE5_URL: url('phase5'),
  })
}

const ROUTES: Record<Exclude<Kind, 'seeded'>, string[]> = {
  pristine: ['project-first.spec.ts'],
  lifecycle: ['project-lifecycle.spec.ts'],
  work: ['create-to-report.spec.ts', 'offline.spec.ts', 'online-map.spec.ts'],
  phase4: ['phase4-reports-exports.spec.ts', 'phase4-roadmap-notes.spec.ts'],
  phase5: ['phase5-data-archive.spec.ts', 'phase5-data-photo.spec.ts', 'phase5-data-storage.spec.ts'],
  temp: ['study-area-write.spec.ts', 'phase7-projects-register.spec.ts'],
}
const routed = Object.values(ROUTES).flat()
const match = (files: string[]) => files.map((f) => new RegExp(`${f.replace(/\./g, '\\.')}$`))

export default live
  ? defineConfig({ ...shared, use: { ...shared.use, baseURL: live } })
  : defineConfig({
      ...shared,
      webServer: (Object.keys(KINDS) as Kind[]).map(server),
      projects: [
        ...(Object.keys(ROUTES) as (keyof typeof ROUTES)[]).map((k) => ({ name: k, testMatch: match(ROUTES[k]), use: { baseURL: url(k) } })),
        { name: 'seeded', testIgnore: match(routed), use: { baseURL: url('seeded') } },
      ],
    })
