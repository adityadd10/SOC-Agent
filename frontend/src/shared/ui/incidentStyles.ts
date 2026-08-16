import type { IncidentSummary } from "@/entities/incident";

/** Shared status/risk color mapping — extracted in Module M33 out of
 * `AlertStreamPage.tsx` (M32, the only prior consumer) once a second
 * dashboard view needed the exact same incident status/risk-band styling.
 * One place to keep in sync as M34/M35 add more incident-rendering views,
 * rather than three independently-drifting copies. */
export const STATUS_STYLES: Record<IncidentSummary["status"], string> = {
  pending_review: "bg-amber-900 text-amber-300",
  escalated: "bg-red-900 text-red-300",
  suppressed: "bg-slate-800 text-slate-400",
  resolved: "bg-emerald-900 text-emerald-300",
  closed: "bg-slate-800 text-slate-500",
};

export function riskBand(score: number | null): string {
  if (score === null) return "text-slate-500";
  if (score >= 80) return "text-red-400";
  if (score >= 55) return "text-orange-400";
  if (score >= 25) return "text-amber-400";
  return "text-slate-400";
}
