/**
 * Typed fetch wrapper — the one place the frontend talks HTTP to the backend
 * (docs/architecture/07-kafka-api-contract.md §3's response envelope and auth
 * conventions live here, not duplicated in every feature's api.ts).
 *
 * Base URL defaults to a browser-reachable host, deliberately not the Docker
 * Compose service name `backend-api` — the browser resolves this URL, not the
 * frontend's own container, so it needs a host-mapped port
 * (infra/docker-compose.yml's `${BACKEND_PORT:-8000}:8000`).
 */

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const API_KEY = import.meta.env.VITE_API_KEY ?? "dev-local-api-key";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": API_KEY,
      ...init?.headers,
    },
  });

  if (!response.ok) {
    throw new ApiError(response.status, `${init?.method ?? "GET"} ${path} failed: ${response.status}`);
  }

  return (await response.json()) as T;
}

/** M7 §3's envelope shape for every real `/api/v1/*` endpoint (unlike
 * `/health`/`/metrics`, which are deliberately outside it — see
 * `health.ts`). `{ error: { code, message, details } }` on failure, per
 * the same doc — `interfaces/api/envelope.py`'s error handler (Module M32)
 * reshapes every `HTTPException` into exactly this on the backend. */
interface Envelope<T> {
  data: T;
  meta: Record<string, unknown>;
}

interface ErrorEnvelope {
  error: { code: number; message: string; details: unknown };
}

/** Calls a real `/api/v1/*` endpoint and unwraps M7 §3's `{data, meta}`
 * envelope — the one place that unwrapping happens, so no feature's
 * `api.ts` has to know the envelope exists. Returns `meta` alongside
 * `data` since list endpoints (`GET /api/v1/incidents`) carry real
 * pagination info (`meta.total`) callers need. */
export async function apiFetchV1<T>(
  path: string,
  init?: RequestInit,
): Promise<{ data: T; meta: Record<string, unknown> }> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": API_KEY,
      ...init?.headers,
    },
  });

  const body = (await response.json()) as Envelope<T> | ErrorEnvelope;

  if (!response.ok) {
    const message = "error" in body ? body.error.message : `${init?.method ?? "GET"} ${path} failed`;
    throw new ApiError(response.status, message);
  }

  const { data, meta } = body as Envelope<T>;
  return { data, meta };
}

/** The browser-reachable base URL for `WS /ws/alerts`
 * (docs/architecture/07-kafka-api-contract.md §2), derived from the same
 * base URL `apiFetch`/`apiFetchV1` use — one source of truth for "where
 * the backend is," not a second env var to keep in sync. A browser
 * `WebSocket` can't set custom headers during the handshake, so the API
 * key travels as a `?api_key=` query param instead
 * (`interfaces/ws/alerts.py`'s documented workaround). */
export function wsUrl(path: string): string {
  const wsBase = API_BASE_URL.replace(/^http/, "ws");
  const separator = path.includes("?") ? "&" : "?";
  return `${wsBase}${path}${separator}api_key=${encodeURIComponent(API_KEY)}`;
}
