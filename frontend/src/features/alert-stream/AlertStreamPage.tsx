import { useState } from "react";
import { useAlertStream } from "@/shared/hooks/useAlertStream";
import { STATUS_STYLES, riskBand } from "@/shared/ui/incidentStyles";
import type { IncidentSummary } from "@/entities/incident";

const STATUS_OPTIONS = [
  "",
  "pending_review",
  "suppressed",
  "escalated",
  "resolved",
  "closed",
] as const;

const CONNECTION_STYLES = {
  connecting: { label: "Connecting…", dot: "bg-slate-400" },
  live: { label: "Live", dot: "bg-emerald-400" },
  disconnected: { label: "Disconnected", dot: "bg-red-400" },
} as const;

export function AlertStreamPage() {
  const [status, setStatus] = useState<string>("");
  const { incidents, total, loading, error, connection } = useAlertStream(
    status ? { status: status as IncidentSummary["status"] } : {},
  );
  const conn = CONNECTION_STYLES[connection];

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-white">Alert Stream</h2>
          <p className="mt-1 text-sm text-slate-400">
            Live feed of every incident the platform has investigated — escalated, suppressed, or
            pending review.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-3 py-1 text-xs font-medium text-slate-300">
          <span className={`h-1.5 w-1.5 rounded-full ${conn.dot}`} />
          {conn.label}
        </span>
      </div>

      <div className="mb-3 flex items-center gap-3">
        <label className="text-xs font-medium text-slate-400" htmlFor="status-filter">
          Status
        </label>
        <select
          id="status-filter"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-sm text-slate-200"
        >
          {STATUS_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {option === "" ? "All statuses" : option.replace("_", " ")}
            </option>
          ))}
        </select>
        <span className="text-xs text-slate-500">{total} total</span>
      </div>

      {error && (
        <p className="mb-3 rounded-md bg-red-950 px-3 py-2 text-sm text-red-300">
          Failed to load incidents: {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : incidents.length === 0 ? (
        <p className="text-sm text-slate-400">No incidents match this filter.</p>
      ) : (
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
              <th className="py-2 pr-4">Status</th>
              <th className="py-2 pr-4">Title</th>
              <th className="py-2 pr-4">Asset</th>
              <th className="py-2 pr-4">Risk</th>
              <th className="py-2 pr-4">Action</th>
              <th className="py-2 pr-4">MITRE</th>
              <th className="py-2 pr-4">Created</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((incident) => (
              <tr
                key={incident.id}
                data-testid="incident-row"
                className="border-b border-slate-900 hover:bg-slate-900/50"
              >
                <td className="py-2 pr-4">
                  <span
                    className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[incident.status]}`}
                  >
                    {incident.status.replace("_", " ")}
                  </span>
                </td>
                <td className="py-2 pr-4 text-slate-200">{incident.title}</td>
                <td className="py-2 pr-4 text-slate-400">{incident.primary_asset_id ?? "—"}</td>
                <td className={`py-2 pr-4 font-medium ${riskBand(incident.risk_score)}`}>
                  {incident.risk_score !== null ? incident.risk_score.toFixed(0) : "—"}
                </td>
                <td className="py-2 pr-4 text-slate-400">{incident.recommended_action ?? "—"}</td>
                <td className="py-2 pr-4 text-slate-500">
                  {incident.mitre_techniques.join(", ") || "—"}
                </td>
                <td className="py-2 pr-4 text-slate-500">
                  {new Date(incident.created_at).toLocaleString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
