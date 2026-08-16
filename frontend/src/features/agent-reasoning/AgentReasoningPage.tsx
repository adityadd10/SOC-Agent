import { useState, type FormEvent } from "react";
import { useIncidentTimeline } from "@/shared/hooks/useIncidentTimeline";
import { useAgentTrace } from "@/shared/hooks/useAgentTrace";
import { approveIncident, type ApprovalAction } from "@/shared/api/incidents";
import { STATUS_STYLES, riskBand } from "@/shared/ui/incidentStyles";
import type { AgentRunStepTrace } from "@/entities/incident";

const APPROVAL_ACTIONS: ApprovalAction[] = ["approve", "override", "escalate", "reject"];

function formatDuration(startedAt: string, completedAt: string): string {
  const ms = new Date(completedAt).getTime() - new Date(startedAt).getTime();
  if (ms < 0) return "—";
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`;
}

function StepCard({ step }: { step: AgentRunStepTrace }) {
  return (
    <li data-testid="trace-step" className="rounded-md border border-slate-800 bg-slate-950/60 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-semibold text-slate-200">{step.node_name}</span>
        <span className="text-xs text-slate-500">{formatDuration(step.started_at, step.completed_at)}</span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        {step.confidence !== null && <span>confidence {(step.confidence * 100).toFixed(0)}%</span>}
        {step.tokens !== null && <span>{step.tokens} tokens</span>}
        {step.cost_usd !== null && <span>${step.cost_usd.toFixed(4)}</span>}
      </div>
      {step.evidence.length > 0 && (
        <ul className="mt-2 list-inside list-disc text-xs text-slate-400">
          {step.evidence.map((item, i) => (
            <li key={i}>
              {item.description ?? JSON.stringify(item)}
              {item.confidence ? ` (confidence ${(item.confidence.value * 100).toFixed(0)}%)` : ""}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-2 flex gap-3 text-xs">
        <details>
          <summary className="cursor-pointer text-slate-500 hover:text-slate-300">input</summary>
          <pre className="mt-1 max-h-48 overflow-auto rounded bg-black/40 p-2 text-slate-400">
            {JSON.stringify(step.input_snapshot, null, 2)}
          </pre>
        </details>
        <details>
          <summary className="cursor-pointer text-slate-500 hover:text-slate-300">output</summary>
          <pre className="mt-1 max-h-48 overflow-auto rounded bg-black/40 p-2 text-slate-400">
            {JSON.stringify(step.output_snapshot, null, 2)}
          </pre>
        </details>
      </div>
    </li>
  );
}

function ApprovalForm({
  incidentId,
  onSubmitted,
}: {
  incidentId: string;
  onSubmitted: () => void;
}) {
  const [action, setAction] = useState<ApprovalAction>("approve");
  const [analystId, setAnalystId] = useState("");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const result = await approveIncident(incidentId, action, analystId, reason || undefined);
      setSuccess(`Recorded: ${result.action} → ${result.final_action}`);
      onSubmitted();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="mt-4 rounded-md border border-slate-800 bg-slate-900 p-3">
      <h4 className="mb-2 text-sm font-semibold text-slate-200">Analyst action</h4>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-medium text-slate-400">
          Action
          <select
            value={action}
            onChange={(e) => setAction(e.target.value as ApprovalAction)}
            className="mt-1 block rounded-md border border-slate-800 bg-slate-950 px-2 py-1 text-sm text-slate-200"
          >
            {APPROVAL_ACTIONS.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs font-medium text-slate-400">
          Analyst ID
          <input
            required
            value={analystId}
            onChange={(e) => setAnalystId(e.target.value)}
            placeholder="analyst-1"
            className="mt-1 block rounded-md border border-slate-800 bg-slate-950 px-2 py-1 text-sm text-slate-200"
          />
        </label>
        <button
          type="submit"
          disabled={submitting || !analystId}
          className="rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-600 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? "Submitting…" : "Submit"}
        </button>
      </div>
      <label className="mt-2 block text-xs font-medium text-slate-400">
        Reason (optional)
        <textarea
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          rows={2}
          className="mt-1 block w-full rounded-md border border-slate-800 bg-slate-950 px-2 py-1 text-sm text-slate-200"
        />
      </label>
      {error && <p className="mt-2 text-xs text-red-300">Failed to record action: {error}</p>}
      {success && <p className="mt-2 text-xs text-emerald-300">{success}</p>}
    </form>
  );
}

export function AgentReasoningPage() {
  const { incidents, loading: listLoading, error: listError, refresh } = useIncidentTimeline();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { detail, trace, loading, error, reload } = useAgentTrace(selectedId);

  function handleApproved() {
    reload();
    refresh();
  }

  return (
    <div>
      <div className="mb-4">
        <h2 className="text-xl font-semibold text-white">Agent Reasoning</h2>
        <p className="mt-1 text-sm text-slate-400">
          The full evidence trail for one incident's LangGraph run — every node's input, output,
          confidence, and retrieved evidence — plus the analyst approve/override action.
        </p>
      </div>

      <div className="flex gap-4">
        <div className="w-72 flex-shrink-0">
          {listError && <p className="mb-2 text-xs text-red-300">Failed to load incidents: {listError}</p>}
          {listLoading ? (
            <p className="text-sm text-slate-400">Loading…</p>
          ) : (
            <ul className="divide-y divide-slate-900 rounded-md border border-slate-900">
              {incidents.map((incident) => (
                <li key={incident.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(incident.id)}
                    className={`block w-full px-3 py-2 text-left hover:bg-slate-900/50 ${
                      selectedId === incident.id ? "bg-slate-900" : ""
                    }`}
                  >
                    <span
                      className={`mb-1 inline-block rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[incident.status]}`}
                    >
                      {incident.status.replace("_", " ")}
                    </span>
                    <div className="truncate text-sm text-slate-200">{incident.title}</div>
                    <div className={`text-xs font-medium ${riskBand(incident.risk_score)}`}>
                      risk {incident.risk_score !== null ? incident.risk_score.toFixed(0) : "—"}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="flex-1">
          {!selectedId ? (
            <p className="text-sm text-slate-400">Select an incident to view its reasoning trace.</p>
          ) : error ? (
            <p className="text-sm text-red-300">Failed to load trace: {error}</p>
          ) : loading || !detail || !trace ? (
            <p className="text-sm text-slate-400">Loading…</p>
          ) : (
            <div>
              <div className="mb-3 flex items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[detail.status]}`}
                >
                  {detail.status.replace("_", " ")}
                </span>
                <h3 className="text-sm font-semibold text-slate-200">{detail.title}</h3>
                {detail.decision && (
                  <span className="text-xs text-slate-500">→ {detail.decision.recommended_action}</span>
                )}
              </div>

              {trace.runs.map((run) => (
                <p key={run.id} className="mb-2 text-xs text-slate-500">
                  {run.model_used} · {run.status} · {run.total_tokens} tokens · $
                  {run.total_cost_usd.toFixed(4)}
                </p>
              ))}

              <ol className="space-y-2">
                {trace.steps.map((step) => (
                  <StepCard key={step.id} step={step} />
                ))}
              </ol>

              <ApprovalForm incidentId={selectedId} onSubmitted={handleApproved} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
