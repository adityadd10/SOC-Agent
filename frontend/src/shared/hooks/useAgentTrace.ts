import { useEffect, useState } from "react";
import { getAgentTrace, getIncidentDetail } from "@/shared/api/incidents";
import type { AgentTrace, IncidentDetail } from "@/entities/incident";

interface AgentTraceState {
  detail: IncidentDetail | null;
  trace: AgentTrace | null;
  loading: boolean;
  error: string | null;
  reload: () => void;
}

/** Agent Reasoning's data source (Module M35) for whichever incident is
 * currently selected: `GET /api/v1/incidents/{id}` (M31, for status/
 * decision context around the trace) and `GET
 * /api/v1/incidents/{id}/agent-trace` (M35, the full per-node trail)
 * fetched together — the view genuinely needs both, not one or the
 * other. `reload()` is exposed so a successful approve/override action
 * (which changes the incident's `status`) can refresh this same panel
 * without a full page reload. */
export function useAgentTrace(incidentId: string | null): AgentTraceState {
  const [detail, setDetail] = useState<IncidentDetail | null>(null);
  const [trace, setTrace] = useState<AgentTrace | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!incidentId) {
      // Resets to the "nothing selected" state if the caller ever clears
      // its selection — defensive (this codebase's page never does today)
      // but the honest reset, same "clear state before an effect's real
      // work" pattern M32/M33 already justified a disable for.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setDetail(null);
      setTrace(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([getIncidentDetail(incidentId), getAgentTrace(incidentId)])
      .then(([detailResult, traceResult]) => {
        if (cancelled) return;
        setDetail(detailResult);
        setTrace(traceResult);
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
  }, [incidentId, reloadToken]);

  return { detail, trace, loading, error, reload: () => setReloadToken((t) => t + 1) };
}
