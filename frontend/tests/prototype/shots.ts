/**
 * Phase 7 gate A: helpers for the screenshots of a direction (docs/web-studio/phase7-prototypes.md lists the
 * required shots). A shot is the real prototype on real data, at native resolution; nothing is retouched.
 */
import { mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

import type { Page } from '@playwright/test'

export type Lang = 'ar' | 'en'
export type Theme = 'light' | 'dark'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')

/** docs/web-studio/phase7/<direction>/ (BNS_PROTO_SHOTS overrides it, e.g. a scratch folder while iterating) */
export function shotDir(direction: 'a' | 'b'): string {
  const dir = process.env.BNS_PROTO_SHOTS ? resolve(process.env.BNS_PROTO_SHOTS, direction) : resolve(ROOT, 'docs', 'web-studio', 'phase7', direction)
  mkdirSync(dir, { recursive: true })
  return dir
}

/** Language and theme for the next page load (the studio's saved interface state). */
export async function prefer(page: Page, lang: Lang, theme: Theme, extra: Record<string, unknown> = {}): Promise<void> {
  await page.addInitScript(
    ([l, t, x]) => localStorage.setItem('bns-studio.ui.v1', JSON.stringify({ lang: l, theme: t, ...(x as object) })),
    [lang, theme, extra] as const,
  )
}

/** Wait until the page is quiet: no open request, then `quietMs` for maps and charts to finish drawing. */
export async function settle(page: Page, quietMs = 800): Promise<void> {
  await page.waitForLoadState('networkidle')
  await page.waitForTimeout(quietMs)
}

/** Save a full-viewport screenshot as <direction>/<name>.png. */
export async function shot(page: Page, direction: 'a' | 'b', name: string): Promise<string> {
  const path = resolve(shotDir(direction), `${name}.png`)
  await page.screenshot({ path, fullPage: false, animations: 'disabled' })
  return path
}
