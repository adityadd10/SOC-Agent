import { useEffect, useRef, useState } from "react";
import { wsUrl } from "@/shared/api/client";
import { listIncidents } from "@/shared/api/incidents";
import type { IncidentListFilters, IncidentSummary } from "@/entities/incident";

export type StreamConnection = "connecting" | "live" | "disconnected";

interface AlertStreamState {
  incidents: IncidentSummary[];
  total: number;
  loading: boolean;
  error: string | null;
  connection: StreamConnection;
}

/** Alert Stream's real data source (Module M32): `GET /api/v1/incidents`
 * for the initial page, then `WS /ws/alerts` for every incident created or
 * updated afterward — a genuine live feed, not a polling simulation
 * (docs/architecture/07-kafka-api-contract.md §2's Redis pub/sub
 * decision). No reconnect-with-backoff yet if the socket drops — a real,
 * deliberate v1 scope cut (`connection` surfaces "disconnected" so the UI
 * is honest about it, rather than silently going stale); Redis is
 * self-hosted infra, not a flaky external dependency, so a dropped
 * connection here is a real bug to notice, not routine flakiness to paper
 * over with automatic retry logic this module didn't build yet.
 *
 * `seenIds` (a ref, not state) tracks which incident ids the view already
 * knows about, populated from the initial fetch and every live message —
 * it's what lets a live "this incident changed" push increment `total`
 * only when the incident is genuinely new, without reading stale state
 * from inside the WebSocket effect's closure (that effect's dependency
 * array is intentionally `[]` — one socket for the component's lifetime —
 * so any state it captured at mount would never update; a ref sidesteps
 * that instead of resubscribing on every incident change). */
export function useAlertStream(filters: IncidentListFilters): AlertStreamState {
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connection, setConnection] = useState<StreamConnection>("connecting");
  const seenIds = useRef<Set<string>>(new Set());
  const filtersKey = JSON.stringify(filters);

  // Initial page load.
  useEffect(() => {
    let cancelled = false;
    // Resets loading back to true on every filter change (not just mount,
    // where it's already true) — a standard "reset before refetch" effect,
    // not the derived-state smell this rule otherwise catches; the
    // `cancelled` flag right above already exists for the exact same
    // stale-response reason the rule is protecting against.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    listIncidents(filters, 1, 50)
      .then((result) => {
        if (cancelled) return;
        seenIds.current = new Set(result.incidents.map((i) => i.id));
        setIncidents(result.incidents);
        setTotal(result.total);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- filtersKey is the stable proxy for `filters`
  }, [filtersKey]);

  // Live updates — one socket for the component's lifetime.
  useEffect(() => {
    const socket = new WebSocket(wsUrl("/ws/alerts"));
    // Same "reset before (re)connecting" case as the effect above.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setConnection("connecting");
    socket.onopen = () => setConnection("live");
    socket.onclose = () => setConnection("disconnected");
    socket.onerror = () => setConnection("disconnected");
    socket.onmessage = (event: MessageEvent<string>) => {
      let summary: IncidentSummary;
      try {
        summary = JSON.parse(event.data) as IncidentSummary;
      } catch {
        return; // malformed message — ignore rather than crash the view
      }
      if (!seenIds.current.has(summary.id)) {
        seenIds.current.add(summary.id);
        setTotal((t) => t + 1);
      }
      setIncidents((prev) => [summary, ...prev.filter((incident) => incident.id !== summary.id)]);
    };
    return () => socket.close();
  }, []);

  return { incidents, total, loading, error, connection };
}
