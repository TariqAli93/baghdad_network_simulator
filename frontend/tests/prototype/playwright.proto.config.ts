import { defineConfig } from '@playwright/test'

// Phase 7 gate A: the screenshots of the two Simulation Studio directions (never part of `pnpm e2e`).
//   BNS_STUDIO_URL=http://127.0.0.1:<your port> pnpm exec playwright test -c tests/prototype/playwright.proto.config.ts \
//     [direction-a]
// Shots go to docs/web-studio/phase7/<direction>/<name>.png at native resolution (device scale factor 1).
// Run it against your own server with a temporary database, never against the studio someone is using.
export default defineConfig({
  testDir: '.',
  testMatch: /.*\.shots\.ts$/,
  timeout: 10 * 60_000,
  retries: 0,
  workers: 1,
  fullyParallel: false,
  reporter: [['list']],
  use: {
    baseURL: process.env.BNS_STUDIO_URL ?? 'http://127.0.0.1:8681',
    channel: 'chrome',
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
  },
})
