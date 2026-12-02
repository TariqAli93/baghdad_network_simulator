/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";
import vuetify from "vite-plugin-vuetify";
import VueDevTools from "vite-plugin-vue-devtools";

import { chunkGroups } from "./build/chunks.ts";

// Development only: the Vite server proxies the API to the studio backend, so the browser sees one origin
// (as in production, where backend/bns_studio serves frontend/dist itself).
const backend = process.env.BNS_STUDIO_BACKEND ?? "http://127.0.0.1:8600";

export default defineConfig({
  plugins: [
    vue(),
    vuetify({
      autoImport: true,
      styles: { configFile: "src/styles/vuetify-settings.scss" },
    }),
    tailwindcss(),
    VueDevTools(),
  ],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: backend, changeOrigin: true },
      "/tiles": { target: backend, changeOrigin: true },
      "/artifacts": { target: backend, changeOrigin: true },
    },
  },
  build: {
    target: "es2022",
    chunkSizeWarningLimit: 1200,
    // one chunk per large library, matched by package name (build/chunks.ts: Vue apart, so no library chunk takes it)
    rolldownOptions: { output: { codeSplitting: { groups: chunkGroups() } } },
  },
  worker: { format: "es" },
  test: {
    environment: "jsdom",
    include: ["tests/unit/**/*.spec.ts"],
    server: { deps: { inline: ["vuetify"] } },
  },
});
