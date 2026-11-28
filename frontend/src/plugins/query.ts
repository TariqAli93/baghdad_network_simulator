import { QueryClient } from '@tanstack/vue-query'

import { ApiError } from '@/api/http'

/**
 * Server state. Runs and their artifacts are immutable, so their queries never go stale (staleTime Infinity on
 * those queries); lists refresh when the window regains focus and on the server's events (src/api/events.ts:
 * one EventSource, started by App.vue, invalidates the keys of each changed topic).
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
