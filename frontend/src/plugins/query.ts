import { QueryClient } from '@tanstack/vue-query'

import { ApiError } from '@/api/http'

/**
 * Server state. Runs and their artifacts are immutable, so their queries never go stale (staleTime Infinity on
 * those queries); lists refresh when the window regains focus and, in Phase 2, on server events (SSE).
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 10 * 60_000,
      refetchOnWindowFocus: true,
      retry: (count, error) => !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
    },
    mutations: { retry: false },
  },
})
