/**
 * The one HTTP client of the studio (also Orval's mutator, so generated clients share it).
 *
 * - Same origin only; state-changing requests carry the session token (X-CSRF-Token) from /api/v1/session.
 * - Errors are the backend's structured errors ({error: {code, message, details}}) as ApiError.
 * - Every request can be cancelled (AbortSignal): Vue Query passes one, so obsolete requests stop.
 */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }

  /** The server did not answer (stopped, or the network layer failed). */
  get offline(): boolean {
    return this.status === 0
  }
}

let token: string | null = null
let tokenRequest: Promise<string> | null = null

async function csrfToken(): Promise<string> {
  if (token) return token
  tokenRequest ??= fetch('/api/v1/session', { credentials: 'same-origin' })
    .then((r) => r.json() as Promise<{ csrf_token: string }>)
    .then((s) => (token = s.csrf_token))
    .finally(() => (tokenRequest = null))
  return tokenRequest
}

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export interface RequestConfig {
  url: string
  method: string
  params?: Record<string, unknown>
  data?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  responseType?: 'json' | 'arraybuffer' | 'text' | 'blob'
}

function query(params?: Record<string, unknown>): string {
  if (!params) return ''
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null) continue
    for (const item of Array.isArray(v) ? v : [v]) q.append(k, String(item))
  }
  const s = q.toString()
  return s ? `?${s}` : ''
}

async function send(config: RequestConfig, retryToken = true): Promise<Response> {
  const method = config.method.toUpperCase()
  const headers: Record<string, string> = { Accept: 'application/json', ...config.headers }
  // a file upload (multipart): the browser sets the Content-Type with its boundary
  const form = typeof FormData !== 'undefined' && config.data instanceof FormData
  if (config.data !== undefined && !form) headers['Content-Type'] ??= 'application/json'
  if (UNSAFE.has(method)) headers['X-CSRF-Token'] = await csrfToken()
  let response: Response
  try {
    response = await fetch(config.url + query(config.params), {
      method,
      headers,
      credentials: 'same-origin',
      signal: config.signal,
      body: config.data === undefined ? undefined : form ? (config.data as FormData) : JSON.stringify(config.data),
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'offline', 'The local server does not answer')
  }
  if (response.status === 403 && UNSAFE.has(method) && retryToken) {
    token = null // the server restarted with a new session token
    return send(config, false)
  }
  return response
}

async function failure(response: Response): Promise<ApiError> {
  try {
    const body = (await response.json()) as { error?: { code?: string; message?: string; details?: Record<string, unknown> } }
    const e = body.error ?? {}
    return new ApiError(response.status, e.code ?? 'http_error', e.message ?? response.statusText, e.details ?? {})
  } catch {
    return new ApiError(response.status, 'http_error', response.statusText)
  }
}

/** Orval mutator and general JSON request. */
export async function request<T>(config: RequestConfig): Promise<T> {
  const response = await send(config)
  if (!response.ok) throw await failure(response)
  if (config.responseType === 'arraybuffer') return (await response.arrayBuffer()) as T
  if (config.responseType === 'text') return (await response.text()) as T
  if (config.responseType === 'blob') return (await response.blob()) as T
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export const api = {
  get: <T>(url: string, params?: Record<string, unknown>, signal?: AbortSignal) =>
    request<T>({ url, method: 'GET', params, signal }),
  post: <T>(url: string, data?: unknown, signal?: AbortSignal) => request<T>({ url, method: 'POST', data, signal }),
  binary: async (url: string, signal?: AbortSignal): Promise<{ data: ArrayBuffer; headers: Headers }> => {
    const response = await send({ url, method: 'GET', signal, headers: { Accept: 'application/octet-stream' } })
    if (!response.ok) throw await failure(response)
    return { data: await response.arrayBuffer(), headers: response.headers }
  },
}

export default request
