# 04 — PostgreSQL Schema

Status: v1 design. Postgres is the system of record — the one store whose data
survives if Qdrant or Neo4j were wiped and rebuilt from it. Concrete DDL/Alembic
migrations get written in Module M9; this doc fixes table shapes and the reasoning
behind them.

## 1. Design decisions

**JSONB over full normalization, for evidence-shaped data.** Tables that hold
variable-shaped, written-once-read-together data — evidence, retrieved documents,
risk factor breakdowns, observables — use `JSONB` columns rather than exploding them
into further join tables. The alternative (a fully normalized `evidence_items` table
with a row per fact) buys referential integrity we don't need — nothing ever queries
"give me all evidence items across all incidents where X," only "give me all evidence
for incident Y," which JSONB answers with zero joins and displays to the dashboard
practically as-is. Postgres JSONB supports GIN indexing if a specific nested field
ever needs to be queried directly, so this isn't a dead end if requirements grow.

**Incidents and alerts are one table, not two.** It's tempting to model "alert" (raw
trigger) and "incident" (confirmed, tracked) as separate entities. They're kept
unified here because every agent-graph run produces exactly one row regardless of
outcome — suppressed, escalated, or auto-remediate-candidate — and the requirement
that "every suppressed alert must still be logged" is trivially satisfied by that row
simply having `status = 'suppressed'` rather than needing a parallel table to keep in
sync. `status` is the field that turns one row into either dashboard's data source
(Alert Stream = all rows; Incident Timeline = rows that progressed past suppression).

**Postgres is authoritative for entity attributes; Neo4j (M5) holds relationships.**
An asset's criticality tier lives in `assets.criticality`, full stop — Neo4j's
`Asset` node carries a synced copy of only the fields relationship-traversal queries
need to filter on, never the source of truth. Conflicts are structurally impossible
because writes to the synced fields only ever originate here (§ M5's sync rule).

## 2. Entity-relationship diagram

```mermaid
erDiagram
    RAW_EVENTS ||--o| NORMALIZED_EVENTS : "produces"
    NORMALIZED_EVENTS }o--o{ INCIDENTS : "via incident_events"
    ASSETS ||--o{ INCIDENTS : "primary_asset"
    USERS ||--o{ INCIDENTS : "primary_actor"
    INCIDENTS ||--o{ AGENT_RUNS : "has"
    AGENT_RUNS ||--o{ AGENT_RUN_STEPS : "has"
    INCIDENTS ||--o| RISK_ASSESSMENTS : "current"
    INCIDENTS ||--o{ DECISIONS : "has"
    INCIDENTS ||--o| REPORTS : "has"
    INCIDENTS ||--o{ VALIDATIONS : "has"
    INCIDENTS ||--o{ HUMAN_APPROVALS : "has"
    INCIDENTS ||--o{ FEEDBACK_EVENTS : "has"
    INCIDENTS ||--o{ ANALYST_NOTES : "has"
    PLAYBOOKS ||--o{ INCIDENTS : "referenced_by (optional)"
    MITRE_TECHNIQUES ||--o{ INCIDENTS : "mapped (via jsonb ref)"
```

## 3. Tables

### `raw_events`

Full-fidelity copy of every `RawEvent` (M3 §1) that crossed Kafka, kept so any
downstream question ("what did the source actually send") never requires replaying
Kafka.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | = `RawEvent.event_id` |
| `source_type` | text | enum-constrained, matches M3 |
| `ingestion_ts` | timestamptz | |
| `raw_payload` | JSONB | |
| `synthetic_ground_truth` | JSONB, nullable | Isolated column — see §4 access rule |
| `created_at` | timestamptz | default now() |

### `normalized_events`

One row per `NormalizedEvent` (M3 §3).

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `raw_event_id` | UUID FK → raw_events.id | |
| `dedup_key` | text | **unique index** — this *is* the dedup enforcement mechanism |
| `category`, `class_name`, `activity_name` | text | |
| `time` | timestamptz | indexed — primary time-range query field |
| `ingested_at` | timestamptz | |
| `severity` | text | enum-constrained |
| `status` | text | enum-constrained |
| `actor`, `device`, `src_endpoint`, `dst_endpoint` | JSONB, nullable | |
| `message` | text | |
| `observables` | JSONB | array of `{type, value}` |
| `unmapped` | JSONB | |
| `synthetic_ground_truth` | JSONB, nullable | copied from `raw_events`, same access rule |
| `created_at` | timestamptz | |

Index: `(dedup_key)` unique; `(time)`; `(category, class_name)`; GIN index on
`observables` for "have we seen this IP before" style queries.

### `assets`

| Column | Type | Notes |
|---|---|---|
| `id` | text PK | e.g. `acct-prod-billing` |
| `name` | text | |
| `criticality` | text | `tier0`\|`tier1`\|`tier2`\|`tier3` |
| `owner` | text | |
| `environment` | text | `production`\|`staging`\|`development` |
| `tags` | JSONB | |
| `created_at`, `updated_at` | timestamptz | |

### `users`

| Column | Type | Notes |
|---|---|---|
| `id` | text PK | |
| `username` | text | |
| `department` | text | |
| `is_privileged` | boolean | |
| `normal_locations` | JSONB | array of region codes |
| `normal_login_hours` | JSONB | e.g. `{start, end, timezone}` |
| `manager_id` | text, nullable | |
| `created_at`, `updated_at` | timestamptz | |

### `incidents`

The central table — one row per LangGraph run's subject.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `title` | text | generated summary line |
| `status` | text | `pending_review`\|`suppressed`\|`escalated`\|`resolved`\|`closed` |
| `primary_asset_id` | text FK → assets.id, nullable | |
| `primary_actor_id` | text FK → users.id, nullable | |
| `ucso_snapshot` | JSONB | the UCSO (M3 §5) at investigation time — frozen copy, not a live join, so a later asset/user record change never rewrites history |
| `preliminary_mitre_candidates` | JSONB | copied from UCSO for fast filtering, avoids unpacking `ucso_snapshot` on every heatmap query |
| `created_at`, `updated_at`, `resolved_at` | timestamptz | |

Index: `(status)`, `(created_at)`, GIN on `preliminary_mitre_candidates`.

### `incident_events` (join table)

| Column | Type | Notes |
|---|---|---|
| `incident_id` | UUID FK → incidents.id | |
| `normalized_event_id` | UUID FK → normalized_events.id | |
| `role` | text | `trigger`\|`supporting` |

PK: `(incident_id, normalized_event_id)`.

### `agent_runs`

One row per LangGraph execution.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `status` | text | `running`\|`completed`\|`failed` |
| `model_used` | text | e.g. `claude-sonnet-5` |
| `total_tokens`, `total_cost_usd` | integer, numeric | feeds M36 cost metrics |
| `started_at`, `completed_at` | timestamptz | feeds M36 latency metrics |

### `agent_run_steps`

The audit-trail backbone — one row per node execution. This table is what makes
"every AI recommendation is auditable" a query, not a promise.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `agent_run_id` | UUID FK → agent_runs.id | |
| `node_name` | text | `parser`\|`correlation`\|`mitre_mapping`\|`risk_assessment`\|`decision`\|`report`\|`threat_intel`\|`investigation`\|`explanation` |
| `input_snapshot` | JSONB | exact `AgentState` slice the node received |
| `output_snapshot` | JSONB | exact output the node produced |
| `confidence` | numeric, nullable | |
| `evidence` | JSONB | supporting alerts / facts cited |
| `retrieved_documents` | JSONB | what Memory Manager returned to this node, with scores |
| `tokens`, `cost_usd` | integer, numeric, nullable | null for the 3 stub nodes in v1 |
| `started_at`, `completed_at` | timestamptz | |

Index: `(agent_run_id, started_at)`.

### `risk_assessments`

Kept separate from `incidents` (rather than columns on it) so re-scoring after
analyst feedback preserves history instead of overwriting the original assessment.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `rule_component_score` | numeric | deterministic component (M1 "never trust the LLM alone") |
| `llm_component_score` | numeric | |
| `final_score` | numeric | weighted combination — weighting formula documented alongside the Risk Assessment Agent (M28) |
| `contributing_factors` | JSONB | array of `{factor, weight, description}` — this is the "explainable" in explainable risk scoring |
| `is_current` | boolean | only one `true` row per incident at a time |
| `created_at` | timestamptz | |

### `decisions`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `source` | text | `agent`\|`analyst` |
| `recommended_action` | text | `escalate`\|`suppress`\|`auto_remediate_candidate` |
| `confidence` | numeric, nullable | null when `source = 'analyst'` |
| `reasoning` | text | |
| `is_override` | boolean | true when an analyst decision disagrees with the prior agent decision |
| `created_at` | timestamptz | |

### `reports`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `agent_run_id` | UUID FK → agent_runs.id | |
| `content` | JSONB | structured report body (Report Agent output, M30) |
| `generated_at` | timestamptz | |

### `validations`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `policy_check_passed`, `confidence_check_passed`, `permission_check_passed`, `hallucination_check_passed` | boolean | |
| `details` | JSONB | per-check explanation, esp. for failures |
| `validated_at` | timestamptz | |

### `human_approvals`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `analyst_id` | text | (v1: free-text identifier — full analyst/user-account model is v2) |
| `action` | text | `approve`\|`override`\|`escalate`\|`reject` |
| `original_recommendation` | text | copied from the `decisions` row being acted on |
| `final_action` | text | |
| `reason` | text, nullable | |
| `decided_at` | timestamptz | |

### `feedback_events`

The record that drives the knowledge-update loop (M1 §5's "every override improves
future investigations").

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `human_approval_id` | UUID FK → human_approvals.id | |
| `correction` | JSONB | what changed vs. the agent's original output |
| `applied_to_knowledge` | boolean | whether Memory Manager has written this back to Qdrant/Neo4j yet |
| `applied_at` | timestamptz, nullable | |
| `created_at` | timestamptz | |

### `analyst_notes`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `incident_id` | UUID FK → incidents.id | |
| `analyst_id` | text | |
| `content` | text | Also embedded into Qdrant's `knowledge_docs` collection (M6) — this row is the source of truth, the embedding is derived. |
| `created_at` | timestamptz | |

### `playbooks`, `policies`

Structural metadata; the retrievable *content* lives in Qdrant (M6), keyed back here
by `source_ref`.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `title` | text | |
| `category` | text | |
| `version` | integer | |
| `is_active` | boolean | |
| `mitre_techniques` | JSONB | array of technique IDs this playbook/policy is relevant to |
| `content` | text | full document; Qdrant stores chunked embeddings of this, not a duplicate copy of meaning |
| `created_at`, `updated_at` | timestamptz | |

### `mitre_techniques`

Canonical reference table — feeds both the deterministic `preliminary_mitre_candidates`
lookup (M3 §5) and the MITRE Heatmap dashboard (M34).

| Column | Type | Notes |
|---|---|---|
| `id` | text PK | e.g. `T1078` |
| `name` | text | |
| `tactics` | JSONB | array — a technique can belong to multiple tactics in real ATT&CK |
| `description` | text | Full text; also embedded into Qdrant's `knowledge_docs`. |

### `audit_log`

Append-only, generic — the catch-all that makes "every suppressed alert is still
logged" and "every AI recommendation is auditable" true even for actions that don't
neatly fit one of the tables above.

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `entity_type` | text | e.g. `incident`, `asset`, `feedback_event` |
| `entity_id` | text | |
| `action` | text | |
| `actor` | text | `system`\|`agent:<node_name>`\|`analyst:<id>` |
| `details` | JSONB | |
| `occurred_at` | timestamptz | |

Index: `(entity_type, entity_id, occurred_at)`.

## 4. Access rule for `synthetic_ground_truth`

Same rule as M3 §4, now at the schema level: no repository outside
`generator/infrastructure` and the M36 evaluation harness's read path may `SELECT`
the `synthetic_ground_truth` column. In v1 this is enforced by code convention
(only those two call sites reference the column) plus a comment on the column
itself; a v2 hardening step would move it to a separate table with its own
restricted DB role, so the boundary is enforced by Postgres grants, not just
discipline.

## 5. Migrations

**Alembic**, autogenerate-assisted but hand-reviewed migrations (autogenerate is a
starting draft, never applied blind — it doesn't know about the `dedup_key` unique
index's intent or JSONB GIN indexes without being told). Alembic runs synchronously
by design even inside the async FastAPI app; this is the standard pattern (a sync
Alembic `env.py` invoked via `run_sync` against the async engine, or simply a
separate sync connection for migrations only) and isn't a real friction point —
migrations are a deploy-time operation, not a request-time one, so they don't need
to be async.
