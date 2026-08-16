/**
 * Typed mirror of `incidents/domain/models.py::IncidentSummary`
 * (docs/architecture/04-postgres-schema.md §3) — the one shape both
 * `GET /api/v1/incidents`'s list response and every `WS /ws/alerts`
 * message use (Module M32), per that Python type's own docstring: the
 * initial page load and every live update after it need to render
 * identically.
 */
export interface IncidentSummary {
  id: string;
  title: string;
  status: "pending_review" | "suppressed" | "escalated" | "resolved" | "closed";
  primary_asset_id: string | null;
  risk_score: number | null;
  recommended_action: "escalate" | "suppress" | "auto_remediate_candidate" | null;
  mitre_techniques: string[];
  created_at: string;
  updated_at: string;
}

/** `GET /api/v1/incidents`'s documented filter set
 * (docs/architecture/07-kafka-api-contract.md §4) — every field optional,
 * mirroring `incidents/domain/models.py::IncidentListFilters`. */
export interface IncidentListFilters {
  status?: IncidentSummary["status"];
  min_risk_score?: number;
  date_from?: string;
  date_to?: string;
  asset_id?: string;
  mitre_technique?: string;
}

/** Typed mirror of `interfaces/api/routers/incidents.py::_detail_to_dict`
 * (Module M31, `human_approvals` added in M33) — `GET
 * /api/v1/incidents/{id}`'s full response. Every nested section is
 * nullable because it reflects a real pipeline stage that may not have
 * run yet or produced nothing (e.g. no risk assessment on a still-running
 * agent run) — the same "honest absence, not a placeholder" rule the
 * Python `IncidentDetail` dataclass follows.
 */
export interface IncidentRiskAssessment {
  rule_component_score: number;
  llm_component_score: number | null;
  final_score: number;
  contributing_factors: { factor: string; weight: number; description: string }[];
}

export interface IncidentDecision {
  recommended_action: string;
  confidence: number | null;
  reasoning: string;
  source: "agent" | "analyst";
  is_override: boolean;
}

export interface IncidentValidation {
  policy_check_passed: boolean;
  confidence_check_passed: boolean;
  permission_check_passed: boolean;
  hallucination_check_passed: boolean;
  details: Record<string, unknown>;
}

export interface IncidentHumanApproval {
  id: string;
  analyst_id: string;
  action: "approve" | "override" | "escalate" | "reject";
  original_recommendation: string;
  final_action: string;
  reason: string | null;
  decided_at: string;
}

/** `reports.content` (M30's `ReportResult`, JSON-serialized) — typed
 * loosely since the dashboard only ever reads `narrative`/`summary` out
 * of it; the full shape is Report Agent's, not this view's, to own. */
export interface IncidentReportContent {
  summary?: string;
  narrative?: string | null;
  [key: string]: unknown;
}

/** `GET /api/v1/incidents/{id}/agent-trace`'s response (Module M35,
 * `interfaces/api/routers/incidents.py::_trace_to_dict`) — every real
 * `AgentRun` this incident has and their full, ordered `AgentRunStep`
 * trail. Deliberately a separate type from `IncidentDetail`: this is the
 * one call that carries the full, genuinely heavy JSONB snapshots
 * (`input_snapshot`/`output_snapshot`/`retrieved_documents`), which the
 * Alert Stream/Incident Timeline views never fetch. */
export interface AgentRunSummary {
  id: string;
  status: "running" | "completed" | "failed";
  model_used: string;
  total_tokens: number;
  total_cost_usd: number;
  started_at: string;
  completed_at: string | null;
}

export interface AgentRunStepTrace {
  id: string;
  agent_run_id: string;
  node_name: string;
  input_snapshot: Record<string, unknown>;
  output_snapshot: Record<string, unknown>;
  confidence: number | null;
  evidence: { description?: string; confidence?: { value: number }; source?: unknown }[];
  retrieved_documents: Record<string, unknown>;
  tokens: number | null;
  cost_usd: number | null;
  started_at: string;
  completed_at: string;
}

export interface AgentTrace {
  runs: AgentRunSummary[];
  steps: AgentRunStepTrace[];
}

export interface IncidentDetail {
  id: string;
  title: string;
  status: IncidentSummary["status"];
  primary_asset_id: string | null;
  primary_actor_id: string | null;
  ucso_snapshot: Record<string, unknown>;
  preliminary_mitre_candidates: string[];
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  risk_assessment: IncidentRiskAssessment | null;
  decision: IncidentDecision | null;
  report: IncidentReportContent | null;
  human_approvals: IncidentHumanApproval[];
  validation: IncidentValidation | null;
  agent_run_step_count: number;
}
