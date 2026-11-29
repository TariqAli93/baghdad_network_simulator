/**
 * WCAG 2 contrast of the design tokens (tests/unit/design-tokens.spec.ts and the design-system document). Colour
 * arithmetic for measuring the interface only; nothing scientific is computed here.
 */

function channels(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as [number, number, number]
}

/** relative luminance (WCAG 2) of a #rrggbb colour */
export function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map((v) => {
    const c = v / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** contrast ratio of two #rrggbb colours (1–21) */
export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)]
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

/** `fg` drawn at `alpha` over `bg` (sRGB compositing, as the browser does): the colour a tint renders as */
export function over(fg: string, bg: string, alpha: number): string {
  const [f, b] = [channels(fg), channels(bg)]
  return `#${f.map((c, i) => Math.round(c * alpha + b[i]! * (1 - alpha)).toString(16).padStart(2, '0')).join('')}`
}
