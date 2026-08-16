import { useState } from "react";
import { useMitreHeatmap } from "@/shared/hooks/useMitreHeatmap";
import type { MitreMappedBy, MitreTechniqueFrequency } from "@/entities/mitre";

// The exact, closed set of ATT&CK Enterprise tactic names, in ATT&CK's own
// kill-chain order — `context_engine/infrastructure/mitre_techniques_reference.py`'s
// own guard against hallucinated tactic names (M19), reused here as the
// column order rather than an alphabetical or first-seen one.
const TACTIC_ORDER = [
  "Reconnaissance",
  "Resource Development",
  "Initial Access",
  "Execution",
  "Persistence",
  "Privilege Escalation",
  "Defense Evasion",
  "Credential Access",
  "Discovery",
  "Lateral Movement",
  "Collection",
  "Command and Control",
  "Exfiltration",
  "Impact",
] as const;

const UNMAPPED_TACTIC = "Unmapped";

function heatStyle(count: number, max: number): string {
  if (count === 0) return "bg-slate-900 text-slate-600 border-slate-800";
  const ratio = max > 0 ? count / max : 0;
  if (ratio >= 0.75) return "bg-red-600 text-white border-red-500";
  if (ratio >= 0.5) return "bg-orange-600 text-white border-orange-500";
  if (ratio >= 0.25) return "bg-amber-600 text-slate-900 border-amber-500";
  return "bg-amber-900 text-amber-200 border-amber-800";
}

/** Groups techniques by tactic, real ATT&CK-navigator style: a technique
 * with multiple tactics (M19's own `tactics: tuple[str, ...]`) appears
 * once under each of its columns, not arbitrarily assigned to one. A
 * technique with no tactic at all (the router's own honest fallback for a
 * counted id outside the reference set) lands in a final `Unmapped`
 * column rather than being dropped. */
function groupByTactic(
  techniques: MitreTechniqueFrequency[],
): { tactic: string; techniques: MitreTechniqueFrequency[] }[] {
  const byTactic = new Map<string, MitreTechniqueFrequency[]>();
  for (const technique of techniques) {
    const tactics = technique.tactics.length > 0 ? technique.tactics : [UNMAPPED_TACTIC];
    for (const tactic of tactics) {
      const bucket = byTactic.get(tactic) ?? [];
      bucket.push(technique);
      byTactic.set(tactic, bucket);
    }
  }
  const order = [...TACTIC_ORDER, UNMAPPED_TACTIC];
  return order
    .filter((tactic) => byTactic.has(tactic))
    .map((tactic) => ({
      tactic,
      techniques: byTactic.get(tactic)!.sort((a, b) => b.incident_count - a.incident_count),
    }));
}

const MAPPED_BY_OPTIONS: { value: MitreMappedBy; label: string; hint: string }[] = [
  {
    value: "preliminary",
    label: "Preliminary",
    hint: "Layer 4's rule-based candidates — present on every incident",
  },
  {
    value: "agent",
    label: "Agent-mapped",
    hint: "The MITRE Mapping Agent's real grounded selection",
  },
];

export function MitreHeatmapPage() {
  const [mappedBy, setMappedBy] = useState<MitreMappedBy>("preliminary");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const { techniques, totalIncidents, loading, error } = useMitreHeatmap({
    mapped_by: mappedBy,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
  });

  const maxCount = techniques.reduce((max, t) => Math.max(max, t.incident_count), 0);
  const columns = groupByTactic(techniques);
  const activeHint = MAPPED_BY_OPTIONS.find((o) => o.value === mappedBy)!.hint;

  return (
    <div>
      <div className="mb-4">
        <h2 className="text-xl font-semibold text-white">MITRE Heatmap</h2>
        <p className="mt-1 text-sm text-slate-400">
          Technique frequency across investigated incidents, grouped by ATT&CK tactic.
        </p>
      </div>

      <div className="mb-4 flex flex-wrap items-end gap-4">
        <div>
          <span className="mb-1 block text-xs font-medium text-slate-400">Mapped by</span>
          <div className="inline-flex rounded-md border border-slate-800 bg-slate-900">
            {MAPPED_BY_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                onClick={() => setMappedBy(option.value)}
                className={`px-3 py-1 text-xs font-medium first:rounded-l-md last:rounded-r-md ${
                  mappedBy === option.value
                    ? "bg-slate-700 text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>
        <label className="text-xs font-medium text-slate-400">
          From
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="mt-1 block rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-sm text-slate-200"
          />
        </label>
        <label className="text-xs font-medium text-slate-400">
          To
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="mt-1 block rounded-md border border-slate-800 bg-slate-900 px-2 py-1 text-sm text-slate-200"
          />
        </label>
        <span className="text-xs text-slate-500">
          {totalIncidents} incident{totalIncidents === 1 ? "" : "s"} in range
        </span>
      </div>

      <p className="mb-3 text-xs text-slate-500">{activeHint}</p>

      {error && (
        <p className="mb-3 rounded-md bg-red-950 px-3 py-2 text-sm text-red-300">
          Failed to load heatmap: {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : columns.length === 0 ? (
        <p className="text-sm text-slate-400">No technique data available.</p>
      ) : (
        <div className="flex gap-3 overflow-x-auto pb-2" data-testid="heatmap-grid">
          {columns.map(({ tactic, techniques: techs }) => (
            <div key={tactic} className="w-44 flex-shrink-0">
              <h3 className="mb-2 truncate text-xs font-semibold uppercase tracking-wide text-slate-400">
                {tactic}
              </h3>
              <div className="flex flex-col gap-1.5">
                {techs.map((technique) => (
                  <div
                    key={`${tactic}-${technique.technique_id}`}
                    data-testid="heatmap-cell"
                    title={technique.name ?? technique.technique_id}
                    className={`rounded-md border px-2 py-1.5 text-xs ${heatStyle(technique.incident_count, maxCount)}`}
                  >
                    <div className="truncate font-medium">{technique.technique_id}</div>
                    <div className="truncate opacity-80">{technique.name ?? "unknown"}</div>
                    <div className="mt-0.5 font-semibold">{technique.incident_count}</div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
