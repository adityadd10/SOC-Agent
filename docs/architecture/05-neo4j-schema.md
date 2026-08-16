# 05 — Neo4j Graph Schema

Status: v1 design. Neo4j answers questions Postgres answers badly: variable-depth
relationship traversal ("what's this asset's blast radius," "have we seen this IP
across unrelated incidents before"). Postgres (M4) remains the source of truth for
entity attributes; this schema holds relationships and a minimal synced attribute
set needed to filter traversals.

## 1. Why Neo4j, not recursive CTEs in Postgres

Postgres *can* do graph traversal via recursive CTEs, and for a fixed, shallow,
known-in-advance hop count it's fine. It stops being fine the moment a query needs
variable-depth traversal across multiple relationship types in one pass — e.g. "find
every incident that shares either a technique, an observable, or a user with this
one, up to 2 hops, ranked by how many shared paths exist." Expressing that as a CTE
means hand-rolling hop-counting and relationship-type-switching logic that has to be
re-derived every time a new relationship type is added. The same query in Cypher is
a single `MATCH` pattern that stays readable as the relationship model grows. Given
this project's explicit goal of demonstrating knowledge-graph reasoning (not just
using Neo4j as decoration), that's the right trade to make even though v1's actual
traversal depth in the shipped correlation queries is modest (1–2 hops) — the schema
is shaped for the queries that matter (blast radius, campaign detection via shared
observables), not for showing off unused depth.

## 2. Write path — who's allowed to touch Neo4j

Per M2's import-linter rule, only `knowledge/infrastructure/` may import the `neo4j`
driver. That rule covers **writes as well as reads** — this is the first doc where
it matters, because Neo4j nodes need to be created/updated in sync with Postgres.
Concretely: when `incidents/application` creates a new incident row, it does not
touch Neo4j itself; it calls `knowledge/application`'s `MemoryManagerService`
(the same service that serves retrieval) with an upsert operation, through the
`knowledge/domain` port interface it already depends on. **Memory Manager is a
gateway for both directions**, not just retrieval — that symmetry was implicit in
M1/M2 and is made explicit here since this is the first place the write side
actually gets exercised.

## 3. Node labels

| Label | Key property | Synced (from Postgres) attributes | Notes |
|---|---|---|---|
| `Asset` | `asset_id` | `criticality`, `environment` | Full record stays in `assets` (M4); only filterable attributes synced. |
| `User` | `user_id` | `is_privileged`, `department` | |
| `Incident` | `incident_id` | `risk_score`, `status`, `created_at` | Full record in `incidents` (M4). |
| `Technique` | `technique_id` (e.g. `T1078`) | `name`, `tactics[]` | Seeded once from `mitre_techniques` (M4), rarely changes. |
| `Observable` | `value` + `type` (composite) | `type` (`ip`\|`domain`\|`hash`\|`email`) | One label for all observable kinds, typed by property — mirrors the `observables[]` design in `NormalizedEvent` (M3 §3); avoids a label per observable type that would need a new label every time a new observable kind shows up. |
| `Playbook` | `playbook_id` | `title` | Lightweight — enough to answer "which playbooks get used for which technique patterns," not a content store (that's Postgres + Qdrant). |

## 4. Relationship types

| Relationship | From → To | Properties | Used by |
|---|---|---|---|
| `HAS_ACCESS_TO` | `(User)-->(Asset)` | `since` | Correlation Agent: is this the user's normal asset, or a first-time access? |
| `INVOLVES_ASSET` | `(Incident)-->(Asset)` | `role` (`primary`\|`related`) | Blast-radius queries. |
| `INVOLVES_USER` | `(Incident)-->(User)` | `role` | |
| `INVOLVES_OBSERVABLE` | `(Incident)-->(Observable)` | | Campaign detection: same IP across unrelated incidents. |
| `MAPPED_TO` | `(Incident)-->(Technique)` | `confidence`, `mapped_by` (`preliminary`\|`mitre_mapping_agent`) | MITRE Heatmap (M34); keeps both the cheap preliminary tag and the agent's own mapping, per M3 §5's reconciliation note — visible as two edges with different `mapped_by`, not a silent overwrite. |
| `SIMILAR_TO` | `(Incident)-->(Incident)` | `similarity_score`, `shared_via` (`technique`\|`observable`\|`asset`\|`user`) | Correlation Agent's graph-based "similar past incidents" query — complements, doesn't replace, Qdrant's semantic similarity (M6); this is *structural* similarity, Qdrant's is *semantic* similarity over incident narratives. Both are checked; they don't always agree, and that disagreement is itself useful evidence. |
| `HANDLED_WITH` | `(Incident)-->(Playbook)` | | Tracks which playbooks actually got used, feeding future playbook-recommendation quality. |
| `SEEN_ON` | `(Observable)-->(Asset)` | `first_seen`, `last_seen` | |

## 5. Example queries this schema is built to answer

```cypher
// Blast radius: everything reachable from this asset within 2 hops
MATCH (a:Asset {asset_id: $assetId})<-[:INVOLVES_ASSET]-(i:Incident)
      -[:INVOLVES_USER|INVOLVES_OBSERVABLE*1..2]-(related)
RETURN DISTINCT related

// Campaign detection: has this IP shown up in any other incident?
MATCH (o:Observable {value: $ip, type: 'ip'})<-[:INVOLVES_OBSERVABLE]-(i:Incident)
RETURN i.incident_id, i.risk_score, i.created_at
ORDER BY i.created_at DESC

// Structural similarity for the Correlation Agent
MATCH (current:Incident {incident_id: $incidentId})-[:MAPPED_TO]->(t:Technique)
      <-[:MAPPED_TO]-(other:Incident)
WHERE other.incident_id <> $incidentId
RETURN other.incident_id, collect(t.technique_id) AS shared_techniques,
       count(t) AS overlap_count
ORDER BY overlap_count DESC
LIMIT 10
```

These three are the actual queries the Memory Manager's graph-retrieval methods
wrap (implemented in `knowledge/infrastructure/neo4j_adapter.py`, Module M22/M23) —
the schema above has no node or relationship type that isn't in service of one of
these (or the write-sync path in §2).

## 6. Constraints and indexes (applied at Neo4j init, Module M8/M22)

```cypher
CREATE CONSTRAINT asset_id_unique IF NOT EXISTS FOR (a:Asset) REQUIRE a.asset_id IS UNIQUE;
CREATE CONSTRAINT user_id_unique IF NOT EXISTS FOR (u:User) REQUIRE u.user_id IS UNIQUE;
CREATE CONSTRAINT incident_id_unique IF NOT EXISTS FOR (i:Incident) REQUIRE i.incident_id IS UNIQUE;
CREATE CONSTRAINT technique_id_unique IF NOT EXISTS FOR (t:Technique) REQUIRE t.technique_id IS UNIQUE;
CREATE INDEX observable_lookup IF NOT EXISTS FOR (o:Observable) ON (o.value, o.type);
```

## 7. What's out of scope for v1

- `ThreatActor` nodes / actor-attribution graph — real attribution modeling needs
  richer TI than the mocked feeds in v1 provide (M1 §6); the `Observable` and
  `Incident` schema above is deliberately what's needed to detect a likely campaign,
  not to name the actor behind it.
- Precomputed/scheduled `SIMILAR_TO` refresh jobs — v1 computes structural
  similarity on demand (§5's query), not via a background job maintaining the edge
  continuously. Fine at v1's data volume; a v2 concern once incident count is large
  enough for the on-demand query to get slow.
