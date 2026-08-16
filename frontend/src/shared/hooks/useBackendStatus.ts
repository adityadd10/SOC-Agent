import { useEffect, useState } from "react";
import { getHealth } from "@/shared/api/health";

export type BackendStatus = "checking" | "connected" | "unreachable";

/** Polls the real backend /health endpoint. This is the skeleton's live proof
 * that the frontend and backend containers can actually reach each other
 * (docs/architecture/02-folder-structure.md §1) — deliberately not mocked. */
export function useBackendStatus(pollIntervalMs = 15_000): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>("checking");

  useEffect(() => {
    let cancelled = false;

    async function check() {
      try {
        const result = await getHealth();
        if (!cancelled) {
          setStatus(result.status === "ok" ? "connected" : "unreachable");
        }
      } catch {
        if (!cancelled) setStatus("unreachable");
      }
    }

    check();
    const interval = setInterval(check, pollIntervalMs);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [pollIntervalMs]);

  return status;
}
