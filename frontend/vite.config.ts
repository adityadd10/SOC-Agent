/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Tailwind v4 needs no separate tailwind.config.js/content-globs — the Vite
// plugin detects usage directly from the module graph. The `@/*` alias is
// defined once, in tsconfig.app.json, and resolved here via Vite's native
// `resolve.tsconfigPaths` (no `vite-tsconfig-paths` plugin needed as of Vite 6+).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    tsconfigPaths: true,
  },
  server: {
    host: true, // listen on 0.0.0.0 — required to reach the dev server from
    // outside its Docker container (Module M10's Dockerfile / infra/docker-compose.yml)
    port: 5173,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    globals: true,
  },
});
