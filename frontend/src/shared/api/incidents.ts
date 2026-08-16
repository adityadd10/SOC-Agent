import { apiFetchV1 } from "@/shared/api/client";
import type {
  AgentTrace,
  IncidentDetail,
  IncidentListFilters,
  IncidentSummary,
} from "@/entities/incident";

export interface IncidentListResult {
  incidents: IncidentSummary[];
  total: number;
}

/** `GET /api/v1/incidents` (backend/src/soc_platform/interfaces/api/routers/incidents.py,
 * Module M32) — Alert Stream's initial page load. */
export async function listIncidents(
  filters: IncidentListFilters = {},
  page = 1,
  pageSize = 20,
): Promise<IncidentListResult> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  params.set("page", String(page));
  params.set("page_size", String(pageSize));

  const { data, meta } = await apiFetchV1<IncidentSummary[]>(`/api/v1/incidents?${params}`);
  return { incidents: data, total: (meta.total as number) ?? data.length };
}

/** `GET /api/v1/incidents/{id}` (Module M31; `human_approvals` added in
 * M33) — the Incident Timeline view's per-incident drill-down, the first
 * feature to actually render this endpoint rather than just curl it. */
export async function getIncidentDetail(incidentId: string): Promise<IncidentDetail> {
  const { data } = await apiFetchV1<IncidentDetail>(`/api/v1/incidents/${incidentId}`);
  return data;
}

/** `GET /api/v1/incidents/{id}/agent-trace` (Module M35) — the Agent
 * Reasoning view's data source: every node this incident's LangGraph
 * run(s) executed, in order, with full input/output/evidence/retrieved
 * documents. */
export async function getAgentTrace(incidentId: string): Promise<AgentTrace> {
  const { data } = await apiFetchV1<AgentTrace>(`/api/v1/incidents/${incidentId}/agent-trace`);
  return data;
}

export type ApprovalAction = "approve" | "override" | "escalate" | "reject";

export interface ApprovalResult {
  id: string;
  incident_id: string;
  action: ApprovalAction;
  original_recommendation: string;
  final_action: string;
  decided_at: string;
}

/** `POST /api/v1/incidents/{id}/approve` — built in M31, first given a
 * real UI in M35's Agent Reasoning view (not Alert Stream/Incident
 * Timeline, which are read-only), but lives here so every feature reads
 * and writes incidents through one client. */
export async function approveIncident(
  incidentId: string,
  action: ApprovalAction,
  analystId: string,
  reason?: string,
): Promise<ApprovalResult> {
  const { data } = await apiFetchV1<ApprovalResult>(`/api/v1/incidents/${incidentId}/approve`, {
    method: "POST",
    body: JSON.stringify({ action, analyst_id: analystId, reason }),
  });
  return data;
}
