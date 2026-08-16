# 07 — Kafka Topics & REST API Contract

Status: v1 design. Closes out Phase 1 — after this doc, Module M8 starts building
the docker-compose stack these contracts describe.

## 1. Kafka topic map

| Topic | Producer | Consumer(s) | Key | Partitions (v1) | Retention |
|---|---|---|---|---|---|
| `raw.aws_cloudtrail` | Generator | `normalization-group` | actor id if extractable, else round-robin | 3 | 7 days |
| `raw.azure_activity` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.gcp_audit` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.windows_event` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.linux_syslog` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.firewall` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.vpn` | Generator | `normalization-group` | same | 3 | 7 days |
| `raw.dns` | Generator | `normalization-group` | same | 3 | 7 days |
| `normalized.events` | Normalization Service | `context-engine-group` (inside `backend-api`) | `actor.user_id` or `device.hostname` — preserves per-entity ordering into Context Engine | 3 | 7 days |
| `normalization.dlq` | Normalization Service | (manual/dev inspection) | `source_type` | 1 | 30 days |

**8 raw topics, not 1.** One topic per source, rather than a single `raw.events`
topic disambiguated by a header field, because each source needs its own mapper
implementation (M3 §3) and its own consumer error-handling — a malformed AWS payload
shouldn't be able to block the DNS mapper behind it in the same partition. Keeping
sources on separate topics means `normalization-group`'s per-source consumers fail
independently.

**One normalized topic, not one per OCSF class.** Once events are OCSF-mapped, the
Context Engine consumes them uniformly regardless of source — a single downstream
topic matches that uniform consumption pattern; splitting it by class would just
reintroduce source-shaped topics one layer later for no consumer that needs it.

**`normalization.dlq` exists so "nothing meaningful gets silently dropped" (M1 §1)
applies to malformed events too**, not just to suppressed-but-valid ones — an event
that fails schema validation lands here with the failure reason attached, rather
than being dropped by the consumer.

**3 partitions, single broker, KRaft mode** — matches M1 §5's "demo-scale, not
throughput-scale" framing. 3 partitions is enough to demonstrate real parallel
consumption (the actual point of using Kafka here) without needing a multi-broker
cluster on a laptop.

## 2. Kafka's boundary — what it's *not* used for

**Decision: live dashboard updates go over Redis pub/sub, not Kafka.** Pushing a new
incident to the connected dashboard's WebSocket is an internal, low-latency fan-out
concern, not an ingestion-pipeline concern — reusing Kafka for it would mean either
a 9th topic with exactly one long-lived consumer (the WebSocket handler) or an
awkward reuse of `normalized.events`, neither of which is what Kafka is for here.
Redis (already in the stack for caching, M8) publishes on an `incidents.updates`
channel; the `interfaces/ws/` handler (M2) subscribes and fans out to connected
clients. This keeps Kafka's role clean: it is the event-streaming layer for
ingestion, not a general-purpose message bus for the whole platform.

## 3. API conventions

- Prefix: `/api/v1/`.
- Response envelope: `{ "data": ..., "meta": {...} }` on success,
  `{ "error": { "code", "message", "details" } }` on failure — one consistent shape,
  no per-endpoint bespoke error format.
- Pagination: `?page=&page_size=` query params, `meta.total` in the response.
- Auth: single API-key/basic-auth mechanism (M1 §5) on every endpoint except
  `/health`; full IAM/RBAC for the platform itself is v2.
- All endpoints async (FastAPI + async SQLAlchemy, per `CLAUDE.md`).

## 4. Endpoint outline

| Method | Path | Purpose | v1? |
|---|---|---|---|
| GET | `/health` | liveness/readiness | v1 |
| GET | `/metrics` | Prometheus-format stub (M1 §5 — endpoint exists, dashboards deferred) | v1 |
| GET | `/api/v1/incidents` | List incidents — filters: `status`, `min_risk_score`, `date_from/to`, `asset_id`, `mitre_technique` | v1 |
| GET | `/api/v1/incidents/{id}` | Full incident detail: current risk assessment, decision, UCSO snapshot | v1 |
| GET | `/api/v1/incidents/{id}/agent-trace` | Full `agent_run_steps` trail for this incident's run(s) — powers the Agent Reasoning dashboard view (M35) | v1 |
| GET | `/api/v1/incidents/{id}/report` | Structured `reports` content (M30) | v1 |
| POST | `/api/v1/incidents/{id}/approve` | Human approval action. Body: `{action: approve\|override\|escalate\|reject, reason?, analyst_id}` — writes `human_approvals` + `feedback_events`, triggers Memory Manager write-back | v1 |
| GET | `/api/v1/mitre/heatmap` | Aggregated technique frequency, filters: `date_from/to`, `mapped_by` | v1 |
| GET | `/api/v1/assets` | Asset inventory listing (reference data for the dashboard) | v1 |
| GET | `/api/v1/analytics/metrics` | M36 evaluation results: precision/recall/F1/suppression rate/latency/cost | v1 |
| GET | `/api/v1/events` | Raw/normalized event browser — dev/debugging aid, not analyst-facing | v1 |
| WS | `/ws/alerts` | Live incident stream, backed by Redis pub/sub (§2) — powers Alert Stream (M32) | v1 |
| POST | `/api/v1/knowledge/search` | Direct semantic search over `knowledge_docs`/`incident_history` | v2 — endpoint reserved, not implemented; frontend's `knowledge-search/` folder (M2) stays empty until this lands |

Full OpenAPI schema (request/response Pydantic models) gets written alongside the
routers themselves in Module M9, not here — this table fixes the contract surface
so M9 isn't inventing endpoints as it goes.

## 5. Phase 1 close-out

This is the last Phase 1 module. Modules M1–M7 now define: the layered and
container architecture (M1), the codebase layout and deployment topology (M2), the
event schemas from ingestion through the UCSO (M3), the Postgres system-of-record
schema (M4), the Neo4j relationship schema (M5), the Qdrant knowledge schema (M6),
and the streaming/API contracts (M7) — everything Phase 2 (M8–M11) needs to stand up
real infrastructure against, with no undefined shapes left for later modules to
improvise.
