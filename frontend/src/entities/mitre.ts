/**
 * Typed mirror of `GET /api/v1/mitre/heatmap`'s response
 * (Module M34, `interfaces/api/routers/mitre.py`) — one row per ATT&CK
 * technique this platform's reference set knows about, `incident_count: 0`
 * included for techniques nothing has matched yet (a real heatmap grid
 * needs cold cells to render at all).
 */
export interface MitreTechniqueFrequency {
  technique_id: string;
  name: string | null;
  tactics: string[];
  incident_count: number;
}

export type MitreMappedBy = "preliminary" | "agent";

/** `GET /api/v1/mitre/heatmap`'s documented filter set
 * (docs/architecture/07-kafka-api-contract.md §4). */
export interface MitreHeatmapFilters {
  date_from?: string;
  date_to?: string;
  mapped_by?: MitreMappedBy;
}
