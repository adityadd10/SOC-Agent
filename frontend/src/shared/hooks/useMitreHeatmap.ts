import { useEffect, useState } from "react";
import { getMitreHeatmap } from "@/shared/api/mitre";
import type { MitreHeatmapFilters, MitreTechniqueFrequency } from "@/entities/mitre";

interface MitreHeatmapState {
  techniques: MitreTechniqueFrequency[];
  totalIncidents: number;
  loading: boolean;
  error: string | null;
}

/** MITRE Heatmap's data source (Module M34): a single `GET
 * /api/v1/mitre/heatmap` fetch, re-run whenever the filter set (mapped_by
 * or date range) changes — an aggregation view, not a live feed, the same
 * "plain GET, no WS" call `useIncidentTimeline` (M33) made for the same
 * reason. */
export function useMitreHeatmap(filters: MitreHeatmapFilters): MitreHeatmapState {
  const [techniques, setTechniques] = useState<MitreTechniqueFrequency[]>([]);
  const [totalIncidents, setTotalIncidents] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const filtersKey = JSON.stringify(filters);

  useEffect(() => {
    let cancelled = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoading(true);
    getMitreHeatmap(filters)
      .then((result) => {
        if (cancelled) return;
        setTechniques(result.techniques);
        setTotalIncidents(result.totalIncidents);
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

  return { techniques, totalIncidents, loading, error };
}
