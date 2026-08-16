import { apiFetch } from "@/shared/api/client";

export interface HealthResponse {
  status: string;
  database: string;
}

/** Calls the backend's real /health endpoint (backend/src/soc_platform/interfaces/api/routers/health.py).
 * Not behind the API key (docs/architecture/07-kafka-api-contract.md §4) — the
 * client still sends the header, which /health simply ignores. */
export function getHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/health");
}
