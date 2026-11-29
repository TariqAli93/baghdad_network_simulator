import { defineConfig } from '@playwright/test'

// Phase 6: the on-demand frontend performance suite (never part of `pnpm e2e`, whose testDir is tests/e2e).
//   BNS_STUDIO_URL=http://127.0.0.1:8681 BNS_PERF_DIST=<the static folder that server serves> BNS_PERF_LABEL=before \
//     pnpm exec playwright test -c tests/perf/playwright.perf.config.ts [--grep startup]
// Results are merged into docs/web-studio/phase6-frontend-perf.json (BNS_PERF_OUT) under series[BNS_PERF_LABEL].
// Run it against your own server with a temporary database, never against the studio someone is using.
export default defineConfig({
  testDir: '.',
  testMatch: /.*\.perf\.ts$/,
  timeout: 20 * 60_000,
  retries: 0,
  workers: 1,
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: process.env.BNS_STUDIO_URL ?? 'http://127.0.0.1:8681',
    channel: 'chrome',
    viewport: { width: 1366, height: 768 },
  },
})
