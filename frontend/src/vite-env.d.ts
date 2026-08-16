/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend base URL, reachable from the *browser* — not the Docker-internal
   * service name (docs/architecture/02-folder-structure.md §4's api client).
   * Defaults to http://localhost:8000 in src/shared/api/client.ts. */
  readonly VITE_API_BASE_URL?: string;
  /** Dev-only platform API key (docs/architecture/01-system-architecture.md §5). */
  readonly VITE_API_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
