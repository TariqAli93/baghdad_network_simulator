// Regenerates the typed API client: OpenAPI from the backend (uv), then Orval.
import { execFileSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..', '..')
const spec = resolve(here, '..', 'openapi.json')
execFileSync('uv', ['run', 'python', '-m', 'bns_studio.openapi_dump', spec], { cwd: root, stdio: 'inherit' })
execFileSync('pnpm', ['exec', 'orval', '--config', 'orval.config.ts'], { cwd: resolve(here, '..'), stdio: 'inherit', shell: true })
