# 03 — Data Models & Event Schemas

Status: v1 design. Defines the contracts that Modules M12–M17 (generator,
normalization) and M18–M20 (context engine) implement against. Field tables +
example JSON only — no code, per Phase 1 scope. Concrete Pydantic models get written
in M9/M12/M16.

This doc covers three schemas, in pipeline order: **RawEvent** (as it enters Kafka),
**NormalizedEvent** (OCSF-aligned, post-Layer-3), and the **Unified Security Context
Object** (post-Layer-4, what actually reaches the agents). `AgentState` — the shape
that flows *through* the LangGraph orchestrator — is deferred to Module M24, since it
belongs to Layer 6's design, not the data-ingestion contracts this doc covers.

## 1. RawEvent — the Kafka envelope

Every source generator (Module M13/M14) produces this envelope, not a bare native
payload — the envelope is what Normalization (Layer 3) needs before it can even
start mapping, regardless of source.

| Field | Type | Required | Notes |
|---|---|---|---|
| `event_id` | UUID | yes | Generated at the source, stable across retries — the basis for de-duplication upstream of the normalized-event dedup key (§3). |
| `source_type` | enum | yes | `aws_cloudtrail`, `azure_activity`, `gcp_audit`, `windows_event`, `linux_syslog`, `firewall`, `vpn`, `dns` |
| `ingestion_ts` | ISO-8601 UTC datetime | yes | When the generator/collector produced this envelope — distinct from the event's own native timestamp, which lives inside `raw_payload` and is extracted properly during normalization (§3). |
| `raw_payload` | JSON object | yes | The untouched, source-native event exactly as that source would emit it (e.g. a real CloudTrail record shape for `aws_cloudtrail`). Normalization reads this; nothing upstream of Layer 3 is allowed to reshape it. |
| `_synthetic_ground_truth` | object, nullable | generator-only | See §4. Present only because this is a synthetic dataset; a real deployment would never have this field. Underscore-prefixed and namespaced so it's unmistakably not part of the real event contract. |

Kafka message key: `source_type` (drives partitioning — Module M7 pins the exact
partition strategy). Topic: `raw.<source_type>` (e.g. `raw.aws_cloudtrail`).

## 2. Dedup key and timestamp normalization

Formalizing the two normalization rules M1 committed to conceptually:

- **Dedup key** = `sha256(source_type + entity_id + action + timestamp_bucket)`,
  where `entity_id` is the primary actor/resource the mapper extracts for that
  source (e.g. IAM ARN for CloudTrail, `host + process` for a Linux syslog line),
  `action` is the normalized activity (§3's `activity_name`), and `timestamp_bucket`
  is the event's native timestamp floored to a 1-second bucket — coarse enough to
  catch retried/duplicate delivery, fine enough not to collapse two genuinely
  distinct events that happen to share actor+action within the same second at
  different sub-second times (rare in synthetic data, but the rule should still be
  correct).
- **Timestamp normalization**: every source's native timestamp (whatever format —
  epoch millis, source-local timezone, etc.) is parsed and stored as UTC
  ISO-8601 with millisecond precision in `NormalizedEvent.time`. `ingestion_ts` from
  the raw envelope is preserved separately as `NormalizedEvent.ingested_at` — the gap
  between the two is itself a useful signal (large gap = delayed/batched log
  delivery, relevant context for correlation later).

## 3. NormalizedEvent — OCSF-aligned

**Decision — implement a pragmatic OCSF subset, not the full schema.** OCSF defines
dozens of classes across categories like System Activity, Findings, IAM, Network
Activity, and Discovery. This project targets the classes that v1's eight sources
actually produce, listed below. Exact numeric `class_uid`/`category_uid` constants
will be pinned against the official OCSF schema registry during Module M16
implementation — the mapping direction (which source maps to which *named* class) is
the architectural decision worth fixing now; the numeric IDs are a lookup-table
detail, not one.

### Common envelope (every NormalizedEvent has these)

| Field | Type | Notes |
|---|---|---|
| `normalized_event_id` | UUID | New ID for the normalized record; `raw_event_id` kept as a foreign reference. |
| `raw_event_id` | UUID | FK back to the `RawEvent.event_id` this was derived from. |
| `dedup_key` | string (sha256 hex) | §2. Unique index in Postgres — this is *how* dedup is enforced, not just computed. |
| `category` | string | OCSF category name, e.g. `Identity & Access Management`, `Network Activity`. |
| `class_name` | string | OCSF class name, e.g. `Authentication`, `DNS Activity`. |
| `activity_name` | string | The normalized action, e.g. `logon`, `logon_failed`, `connection_allowed`. |
| `time` | ISO-8601 UTC datetime | Normalized event time (§2). |
| `ingested_at` | ISO-8601 UTC datetime | From `RawEvent.ingestion_ts`. |
| `severity` | enum | `informational` / `low` / `medium` / `high` / `critical` — mapped from source-native severity where one exists, else inferred by the mapper's rule table. |
| `status` | enum | `success` / `failure` / `unknown`. |
| `actor` | object | `{ user_id, username, account_id, source_ip }` — nullable subfields where a source doesn't provide them. |
| `device` | object, nullable | `{ hostname, ip, os }` — populated for host-based sources (Windows/Linux). |
| `src_endpoint` / `dst_endpoint` | object, nullable | `{ ip, port, domain }` — populated for network-shaped sources (firewall, VPN, DNS). |
| `message` | string | Human-readable summary, either source-native or synthesized by the mapper. |
| `observables` | array | Extracted typed values worth correlating on later — IPs, hashes, domains, usernames — each tagged with a type, so Layer 4/6 can query "have we seen this observable before" without re-parsing `raw_payload`. |
| `unmapped` | JSON object | Source-native fields that don't cleanly map to an OCSF attribute above. Nothing is silently dropped — anything the mapper can't place goes here, preserving full fidelity back to `raw_payload` without polluting the typed fields. |
| `raw_event_ref` | UUID | Same as `raw_event_id` — kept redundantly named to make clear that downstream consumers can always retrieve the untouched original if `unmapped` isn't enough. |
| `_synthetic_ground_truth` | object, nullable | Carried through unchanged from `RawEvent` (§4). |

### Source → OCSF class mapping (v1)

| `source_type` | Target OCSF class | Typical `activity_name` values |
|---|---|---|
| `aws_cloudtrail` | API Activity, or Authentication for `ConsoleLogin`/`AssumeRole` events | `console_login`, `assume_role`, `create_user`, `put_bucket_policy`, ... |
| `azure_activity` | API Activity, or Authentication for sign-in events | `sign_in`, `role_assignment`, `resource_write`, ... |
| `gcp_audit` | API Activity | `iam_setPolicy`, `storage_setIamPermissions`, ... |
| `windows_event` | Authentication (4624/4625), Process Activity (4688), or User Access Management, keyed off native Event ID | `logon`, `logon_failed`, `process_create`, `privilege_use` |
| `linux_syslog` | Process Activity, or Authentication for `sshd`/`sudo` lines | `process_create`, `ssh_logon`, `sudo_exec` |
| `firewall` | Network Activity | `connection_allowed`, `connection_denied` |
| `vpn` | Authentication, then Network Activity for the resulting tunnel | `vpn_connect`, `vpn_disconnect`, `vpn_auth_failed` |
| `dns` | DNS Activity | `dns_query`, `dns_response` |

Each row above becomes one mapper implementation in `normalization/infrastructure/`
(M16) — one file per source, all conforming to a single `SourceMapper` interface
defined in `normalization/domain/` (M2's dependency-direction rule applies here too).

## 4. Synthetic ground truth metadata

Because there's no real environment to derive labels from, the generator attaches
ground truth **as clearly out-of-band metadata**, never as a field the pipeline
treats as real signal:

| Field | Type | Notes |
|---|---|---|
| `is_malicious` | boolean | Ground truth the platform is never allowed to read except in the Module M36 evaluation harness. |
| `attack_technique` | string, nullable | MITRE technique ID the generator was simulating, if any — the value Module M36 checks the MITRE Mapping Agent's output against. |
| `scenario_id` | string, nullable | Which named attack scenario (e.g. `credential_stuffing_01`) this event belongs to, for grouping multi-event attack chains in evaluation. |
| `behavior_class` | enum | `normal` / `suspicious` / `malicious` — the generator's own label, coarser than `is_malicious`, useful for generating a balanced dataset (Module M15). |

**Decision — this field is never read by anything except the generator (writing it)
and the evaluation harness (reading it).** Every module between (normalization,
context engine, agents, validation) must treat `_synthetic_ground_truth` as
nonexistent. This is enforced the same way as the knowledge-layer gateway rule: an
import-linter / lint rule forbidding any module outside `generator/` and the
evaluation harness (M36) from referencing the field name. The reason isn't
pedantry — a system that peeked at its own answer key would make every claim in
Module M36's precision/recall numbers meaningless.

## 5. Unified Security Context Object (UCSO)

The object Layer 4 (Context Engine, Modules M18–M20) builds from a `NormalizedEvent`
and hands to Layer 6. This is what agents actually reason over — they never see a
bare `NormalizedEvent`.

| Field | Type | Notes |
|---|---|---|
| `event` | NormalizedEvent | The full normalized event, embedded. |
| `asset` | AssetContext, nullable | `{ asset_id, name, criticality (tier0–tier3), owner, environment, tags[] }` — null if the event's device/resource isn't in the asset inventory (itself a signal: unknown assets are inherently higher-attention). |
| `actor` | ActorContext, nullable | `{ user_id, username, department, is_privileged, normal_locations[], normal_login_hours }` — the user/IAM baseline this event is compared against. |
| `threat_intel` | ThreatIntelContext | `{ ip_reputation (clean/suspicious/malicious/unknown), known_malicious: bool, sources[], last_seen }` — from Layer 4's TI lookups (mocked feeds in v1, per M1 §6). |
| `geo` | GeoContext, nullable | `{ country, city, lat, lon, distance_from_normal_km, is_anomalous_location }`. |
| `preliminary_mitre_candidates` | string[] | Technique IDs from a **deterministic, rule-based** lookup table (event signature → technique) — cheap and fast, computed here so the graph doesn't start Layer 6 from nothing. This is intentionally shallower than the MITRE Mapping Agent's own output (see note below). |
| `historical_context` | HistoricalContext | `{ related_incident_ids[], similar_event_count_24h, related_alert_ids[] }` — from querying Postgres/Neo4j via the Memory Manager during context-building. |
| `context_metadata` | object | `{ enrichment_completeness: { asset: bool, actor: bool, threat_intel: bool, geo: bool, historical: bool }, enriched_at }` — records which sub-lookups actually succeeded, so a partially-enriched UCSO (e.g. TI lookup timed out) is visible to agents and validators rather than silently looking complete. |

**Reconciling `preliminary_mitre_candidates` (Layer 4) with the MITRE Mapping Agent
(Layer 6):** these are deliberately two different mechanisms, not a duplication.
Layer 4's version is a static, deterministic lookup — fast, no LLM, no retrieval,
answers "what does this *specific event's* signature typically map to." The MITRE
Mapping Agent (Module M27) reasons over the *correlated set* of events the
Correlation Agent already assembled, using Memory Manager retrieval over MITRE
reference docs, to answer a harder question: "what technique or technique *chain*
does this whole picture represent." The agent's output supersedes and can disagree
with the preliminary candidates; both are kept in the final report's evidence trail
so an analyst can see where the two agreed or diverged.

### Example UCSO (abbreviated)

```json
{
  "event": {
    "normalized_event_id": "…",
    "category": "Identity & Access Management",
    "class_name": "Authentication",
    "activity_name": "console_login",
    "time": "2026-08-06T02:14:07.331Z",
    "severity": "medium",
    "status": "success",
    "actor": { "user_id": "u-4821", "username": "j.alvarez", "source_ip": "203.0.113.44" }
  },
  "asset": { "asset_id": "acct-prod-billing", "criticality": "tier1", "environment": "production" },
  "actor": { "user_id": "u-4821", "is_privileged": true, "normal_locations": ["US-CA"] },
  "threat_intel": { "ip_reputation": "unknown", "known_malicious": false, "sources": [] },
  "geo": { "country": "RO", "is_anomalous_location": true, "distance_from_normal_km": 9120 },
  "preliminary_mitre_candidates": ["T1078"],
  "historical_context": { "related_incident_ids": [], "similar_event_count_24h": 2 },
  "context_metadata": { "enrichment_completeness": { "asset": true, "actor": true, "threat_intel": true, "geo": true, "historical": true } }
}
```

## 6. Validation rules (enforced at normalization, M17)

- Every `NormalizedEvent` must resolve to exactly one `category`/`class_name` pair —
  a mapper that can't confidently classify an event routes it to a
  `class_name: "Unmapped"` bucket rather than guessing, and that bucket is monitored
  (an unmapped-rate spike means a source's schema drifted or a new event type
  appeared).
- `time` must parse and must not be in the future beyond a small clock-skew
  tolerance (protects against a malformed source timestamp silently corrupting
  correlation windows later).
- `dedup_key` collisions within the configured bucket window are dropped before
  reaching Postgres, but the drop itself is counted (metrics stub from M1 §5), not
  silent.

## 7. Deferred to later modules

- `AgentState` (the LangGraph shared state schema) — Module M24, Layer 6 design.
- Concrete Postgres table DDL for storing `NormalizedEvent`/UCSO — Module M4.
- Neo4j node/relationship types for assets, users, incidents — Module M5.
- Qdrant payload schema for playbooks/policies/incidents/MITRE docs — Module M6.
- OpenAPI request/response shapes for the endpoints that serve these objects to the
  frontend — Module M7.
