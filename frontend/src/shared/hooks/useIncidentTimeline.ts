import { useEffect, useState } from "react";
import { listIncidents } from "@/shared/api/incidents";
import type { IncidentSummary } from "@/entities/incident";

interface IncidentTimelineState {
  incidents: IncidentSummary[];
  loading: boolean;
  error: string | null;
}

/** Incident Timeline's real data source (Module M33): a single `GET
 * /api/v1/incidents` page load, deliberately **not** the live `WS
 * /ws/alerts` feed `useAlertStream` (M32) subscribes to — this is an
 * investigative, "what actually happened, in order" view of incidents
 * that survived triage, not a live operational feed. Re-fetches on demand
 * via `refresh()` instead.
 *
 * `docs/architecture/04-postgres-schema.md`'s own words define the scope:
 * "Alert Stream = all rows; Incident Timeline = rows that progressed past
 * suppression." The backend has no "not suppressed" filter (`status` is
 * single-value equality, M32's documented filter set) — filtering out
 * `suppressed` is this view's own presentation concern, applied here
 * rather than requesting a new backend filter shape for one client.
 */
export function useIncidentTimeline(): IncidentTimelineState & { refresh: () => void } {
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  useEffect(() => {
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    listIncidents({}, 1, 100)
      .then((result) => {
        if (cancelled) return;
        const timelineIncidents = result.incidents
          .filter((incident) => incident.status !== "suppressed")
          .sort((a, b) => b.created_at.localeCompare(a.created_at));
        setIncidents(timelineIncidents);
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
  }, [refreshToken]);

  return { incidents, loading, error, refresh: () => setRefreshToken((t) => t + 1) };
}
