import { useState, type ReactNode } from "react";
import { useIncidentTimeline } from "@/shared/hooks/useIncidentTimeline";
import { getIncidentDetail } from "@/shared/api/incidents";
import { STATUS_STYLES, riskBand } from "@/shared/ui/incidentStyles";
import type { IncidentDetail, IncidentSummary } from "@/entities/incident";

const CHECK_LABELS: { key: keyof NonNullable<IncidentDetail["validation"]>; label: string }[] = [
  { key: "policy_check_passed", label: "Policy" },
  { key: "confidence_check_passed", label: "Confidence" },
  { key: "permission_check_passed", label: "Permission" },
  { key: "hallucination_check_passed", label: "Grounding" },
];

function CheckBadge({ passed, label }: { passed: boolean; label: string }) {
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
        passed ? "bg-emerald-900 text-emerald-300" : "bg-red-900 text-red-300"
      }`}
    >
      {label} {passed ? "✓" : "✗"}
    </span>
  );
}

/** One incident's full lifecycle, assembled from `GET
 * /api/v1/incidents/{id}` (M31) into a real chronological timeline —
 * created → risk assessed → decided → validated → every analyst action
 * (M33's own addition to that endpoint) → resolved — rather than only the
 * latest-state summary the Alert Stream table already shows. */
function IncidentDetailTimeline({ detail }: { detail: IncidentDetail }) {
  const steps: { at: string; label: string; body: ReactNode }[] = [];

  steps.push({
    at: detail.created_at,
    label: "Incident created",
    body: (
      <span className="text-slate-400">
        {detail.primary_asset_id ?? "unknown asset"}
        {detail.primary_actor_id ? ` · ${detail.primary_actor_id}` : ""}
      </span>
    ),
  });

  if (detail.risk_assessment) {
    steps.push({
      at: detail.created_at,
      label: "Risk assessed",
      body: (
        <div className="text-slate-400">
          <span className={`font-medium ${riskBand(detail.risk_assessment.final_score)}`}>
            {detail.risk_assessment.final_score.toFixed(0)}
          </span>{" "}
          final (rule {detail.risk_assessment.rule_component_score.toFixed(0)}
          {detail.risk_assessment.llm_component_score !== null
            ? ` · llm ${detail.risk_assessment.llm_component_score.toFixed(0)}`
            : ""}
          )
          {detail.risk_assessment.contributing_factors.length > 0 && (
            <ul className="mt-1 list-inside list-disc text-xs text-slate-500">
              {detail.risk_assessment.contributing_factors.map((factor, i) => (
                <li key={i}>
                  {factor.factor} ({factor.weight >= 0 ? "+" : ""}
                  {factor.weight}) — {factor.description}
                </li>
              ))}
            </ul>
          )}
        </div>
      ),
    });
  }

  if (detail.decision) {
    steps.push({
      at: detail.created_at,
      label: `Decision: ${detail.decision.recommended_action}`,
      body: (
        <div className="text-slate-400">
          <span className="text-xs text-slate-500">
            {detail.decision.source}
            {detail.decision.is_override ? " (override)" : ""}
            {detail.decision.confidence !== null
              ? ` · confidence ${(detail.decision.confidence * 100).toFixed(0)}%`
              : ""}
          </span>
          <p className="mt-1">{detail.decision.reasoning}</p>
        </div>
      ),
    });
  }

  if (detail.validation) {
    steps.push({
      at: detail.created_at,
      label: "Validated",
      body: (
        <div className="flex flex-wrap gap-1.5">
          {CHECK_LABELS.map(({ key, label }) => (
            <CheckBadge key={key} passed={detail.validation![key] as boolean} label={label} />
          ))}
        </div>
      ),
    });
  }

  for (const approval of detail.human_approvals) {
    steps.push({
      at: approval.decided_at,
      label: `${approval.action} by ${approval.analyst_id}`,
      body: (
        <div className="text-slate-400">
          <span className="text-xs text-slate-500">final action: {approval.final_action}</span>
          {approval.reason && <p className="mt-1">{approval.reason}</p>}
        </div>
      ),
    });
  }

  if (detail.resolved_at) {
    steps.push({ at: detail.resolved_at, label: "Resolved", body: null });
  }

  return (
    <div className="border-t border-slate-800 bg-slate-950/60 px-4 py-4">
      {detail.report?.narrative && (
        <p className="mb-4 rounded-md bg-slate-900 px-3 py-2 text-sm text-slate-300">
          {detail.report.narrative}
        </p>
      )}
      <ol className="space-y-3 border-l border-slate-800 pl-4">
        {steps.map((step, i) => (
          <li key={i} className="relative">
            <span className="absolute -left-[21px] top-1 h-2 w-2 rounded-full bg-slate-600" />
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-medium text-slate-200">{step.label}</span>
              <span className="text-xs text-slate-500">{new Date(step.at).toLocaleString()}</span>
            </div>
            {step.body && <div className="mt-0.5 text-sm">{step.body}</div>}
          </li>
        ))}
      </ol>
      {detail.preliminary_mitre_candidates.length > 0 && (
        <p className="mt-4 text-xs text-slate-500">
          MITRE: {detail.preliminary_mitre_candidates.join(", ")}
        </p>
      )}
    </div>
  );
}

export function IncidentTimelinePage() {
  const { incidents, loading, error, refresh } = useIncidentTimeline();
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, IncidentDetail>>({});
  const [detailError, setDetailError] = useState<Record<string, string>>({});

  function toggle(incident: IncidentSummary) {
    if (expandedId === incident.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(incident.id);
    if (!details[incident.id]) {
      getIncidentDetail(incident.id)
        .then((detail) => setDetails((prev) => ({ ...prev, [incident.id]: detail })))
        .catch((err: unknown) =>
          setDetailError((prev) => ({
            ...prev,
            [incident.id]: err instanceof Error ? err.message : String(err),
          })),
        );
    }
  }

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-white">Incident Timeline</h2>
          <p className="mt-1 text-sm text-slate-400">
            Incidents that progressed past suppression, in chronological order — click one to see
            its full investigation lifecycle.
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="rounded-md border border-slate-800 bg-slate-900 px-3 py-1 text-xs font-medium text-slate-300 hover:bg-slate-800"
        >
          Refresh
        </button>
      </div>

      {error && (
        <p className="mb-3 rounded-md bg-red-950 px-3 py-2 text-sm text-red-300">
          Failed to load incidents: {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : incidents.length === 0 ? (
        <p className="text-sm text-slate-400">No incidents have progressed past suppression yet.</p>
      ) : (
        <ul className="divide-y divide-slate-900 rounded-md border border-slate-900">
          {incidents.map((incident) => (
            <li key={incident.id} data-testid="timeline-item">
              <button
                type="button"
                onClick={() => toggle(incident)}
                className="flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-slate-900/50"
              >
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[incident.status]}`}
                >
                  {incident.status.replace("_", " ")}
                </span>
                <span className="flex-1 text-sm text-slate-200">{incident.title}</span>
                <span className={`text-sm font-medium ${riskBand(incident.risk_score)}`}>
                  {incident.risk_score !== null ? incident.risk_score.toFixed(0) : "—"}
                </span>
                <span className="text-xs text-slate-500">
                  {new Date(incident.created_at).toLocaleString()}
                </span>
                <span className="text-slate-600">{expandedId === incident.id ? "▾" : "▸"}</span>
              </button>
              {expandedId === incident.id &&
                (detailError[incident.id] ? (
                  <p className="border-t border-slate-800 px-4 py-3 text-sm text-red-300">
                    Failed to load detail: {detailError[incident.id]}
                  </p>
                ) : details[incident.id] ? (
                  <IncidentDetailTimeline detail={details[incident.id]} />
                ) : (
                  <p className="border-t border-slate-800 px-4 py-3 text-sm text-slate-400">
                    Loading…
                  </p>
                ))}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
