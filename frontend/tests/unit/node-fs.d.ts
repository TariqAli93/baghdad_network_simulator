/**
 * The one Node API the unit tests use to read a stylesheet from disk (Vitest hands CSS imports over empty, even with
 * ?raw). The app's tsconfig does not load @types/node (it would change browser globals such as setTimeout).
 */
declare module 'node:fs' {
  export function readFileSync(path: URL, encoding: 'utf8'): string
}
