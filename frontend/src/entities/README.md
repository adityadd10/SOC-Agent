Typed domain models mirroring backend contracts (Incident, Alert, AgentState,
Evidence, RiskScore — docs/architecture/03-event-schemas.md,
docs/architecture/04-postgres-schema.md). Populated starting with whichever
feature module first needs to consume `/api/v1/incidents` or similar (M32+).

**`incident.ts`** (Module M32) — `IncidentSummary`/`IncidentListFilters`,
typed mirrors of `incidents/domain/models.py`'s Python dataclasses of the
same names. One shape shared by `GET /api/v1/incidents`'s list response
*and* every `WS /ws/alerts` push message, matching the backend type's own
docstring: the Alert Stream view's initial page and every live update
after it render identically because they're literally the same shape.

**`incident.ts` — `IncidentDetail`** (Module M33) — the typed mirror of
`GET /api/v1/incidents/{id}`'s full response
(`interfaces/api/routers/incidents.py::_detail_to_dict`), not the Python
`IncidentDetail` dataclass directly — the router reshapes nested value
objects (`Confidence`, `RiskScore`) to plain numbers before they cross the
wire, so this type mirrors what the frontend actually receives. Includes
`IncidentHumanApproval`, the one field M33 added to the backend response
itself (every analyst action on an incident, not just the latest agent
state) so the Incident Timeline view can render a real lifecycle.

**`mitre.ts`** (Module M34) — `MitreTechniqueFrequency`/
`MitreHeatmapFilters`, typed mirrors of `GET /api/v1/mitre/heatmap`'s
response (`interfaces/api/routers/mitre.py`). One row per ATT&CK
technique in the platform's reference set, `incident_count: 0` included
for techniques nothing has matched yet — the MITRE Heatmap view needs
cold cells to render a real grid, not just a sparse list of hits.

**`incident.ts` — `AgentTrace`** (Module M35) — the typed mirror of
`GET /api/v1/incidents/{id}/agent-trace`'s response
(`interfaces/api/routers/incidents.py::_trace_to_dict`): every real
`AgentRun` an incident has and their full, ordered `AgentRunStep` trail
(`input_snapshot`/`output_snapshot`/`evidence`/`retrieved_documents`
included) — deliberately a separate type from `IncidentDetail`, since
this is the one call carrying the genuinely heavy per-step JSONB the
other two dashboard views never fetch.
