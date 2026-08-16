import { apiFetchV1 } from "@/shared/api/client";
import type { MitreHeatmapFilters, MitreMappedBy, MitreTechniqueFrequency } from "@/entities/mitre";

export interface MitreHeatmapResult {
  techniques: MitreTechniqueFrequency[];
  mappedBy: MitreMappedBy;
  totalIncidents: number;
}

/** `GET /api/v1/mitre/heatmap` (`interfaces/api/routers/mitre.py`,
 * Module M34) — the MITRE Heatmap view's data source. `mapped_by` and
 * `total_incidents` come back in `meta`, not `data`, since they describe
 * the aggregation as a whole rather than any one technique row. */
export async function getMitreHeatmap(
  filters: MitreHeatmapFilters = {},
): Promise<MitreHeatmapResult> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }

  const { data, meta } = await apiFetchV1<MitreTechniqueFrequency[]>(
    `/api/v1/mitre/heatmap?${params}`,
  );
  return {
    techniques: data,
    mappedBy: (meta.mapped_by as MitreMappedBy) ?? "preliminary",
    totalIncidents: (meta.total_incidents as number) ?? 0,
  };
}
