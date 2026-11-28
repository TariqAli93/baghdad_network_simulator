import { defineConfig } from '@playwright/test'

// End-to-end checks against the studio served by the backend (production build on 127.0.0.1:8600).
// Uses the installed Chrome (no browser download); start the server with run-web.ps1 first.
export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 60_000,
  retries: 0,
  // one worker: every spec talks to the same server, database and experiments folder (stateful integration
  // tests); parallel files raced on that shared state (Phase 4: a deleted row checked while another file wrote)
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.BNS_STUDIO_URL ?? 'http://127.0.0.1:8600',
    channel: 'chrome',
    viewport: { width: 1366, height: 768 },
    screenshot: 'only-on-failure',
  },
})
