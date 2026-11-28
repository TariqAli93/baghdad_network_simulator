import { defineConfig } from 'orval'

// The backend's OpenAPI document is the contract (written by `pnpm gen:api`, never edited by hand).
// One file per API tag; models in ./model; every call goes through src/api/http.ts (CSRF, errors, cancellation).
export default defineConfig({
  studio: {
    input: { target: './openapi.json' },
    output: {
      mode: 'tags-split',
      target: './src/api/generated/endpoints.ts',
      schemas: './src/api/generated/model',
      client: 'vue-query',
      httpClient: 'axios', // axios-style call config for the mutator; no axios dependency
      clean: true,
      override: {
        mutator: { path: './src/api/http.ts', name: 'request' },
        query: { signal: true },
      },
    },
  },
})
