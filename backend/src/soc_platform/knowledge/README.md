# Knowledge Layer (Layer 5) — M21 Qdrant ingestion, M22 Neo4j population, M23 Memory Manager

Module M21 built the ingestion (write) path into Qdrant's `knowledge_docs`
collection (`docs/architecture/06-qdrant-design.md`). Module M22 built the
equivalent write path into Neo4j (`docs/architecture/05-neo4j-schema.md`).
Module M23 builds the payoff: `MemoryManagerService`, the sole retrieval
gateway for agents (`docs/architecture/01-system-architecture.md` §5,
CLAUDE.md) — the one class in this codebase permitted to hold a live
Qdrant/Neo4j client at runtime. **Phase 6 (Knowledge Layer) is complete as
of this module.**

## What's here

- `domain/models.py` — `DocType`, `SourceDocument` (a full document, pre-chunk),
  `DocumentChunk` (matches the `knowledge_docs` payload schema exactly,
  M6 §3). `DocumentChunk.point_id()` is a deterministic UUID5 from
  `(doc_id, chunk_index)` — re-ingesting the same document upserts in place.
- `domain/chunking.py` — `chunk_text()`, the fixed ~400-word/~50-word-overlap
  rule from M6 §3 (`token` approximated as `word`, documented as such).
- `domain/ports.py` — `EmbeddingService`, `VectorStore`. Narrow: upsert and
  collection setup only, no `retrieve()` yet (Module M23).
- `application/ingest.py` — `IngestKnowledgeDocsUseCase`: chunk every
  document, embed every chunk in one batched call, upsert.
- `infrastructure/qdrant_adapter.py` — `QdrantVectorStore`, the only concrete
  `VectorStore` and the only module in this codebase permitted to import
  `qdrant_client`. Creates the collection (384-dim, cosine) and payload
  indexes on `doc_type`/`mitre_techniques` (M6 §5) idempotently.
- `infrastructure/bge_embedding_service.py` — `BgeEmbeddingService`, the only
  concrete `EmbeddingService`: BGE (`bge-small-en-v1.5`), self-hosted via
  `sentence-transformers`, per M6 §1's decision (re-confirmed below).
- `infrastructure/models.py` — `PlaybookModel`/`PolicyModel` ORM, exactly
  M4 §3's `playbooks`/`policies` shape: structural metadata plus the full
  `content` column — Postgres is the source of truth for that content,
  Qdrant only stores chunked embeddings of it.
- `infrastructure/seed_content.py` — the actual playbook/policy content:
  5 real playbooks + 1 real policy, hand-authored to cover exactly the
  attack shapes `generator/domain/scenario_catalog.py` already simulates
  (brute force, impossible travel, privilege escalation/credential
  creation, log tampering, process execution/C2).
- `infrastructure/document_loaders.py` — pulls `SourceDocument`s from
  Postgres: active playbooks, active policies, and (reusing Module M19's
  repository as-is) all 16 real MITRE technique reference entries.
- `interfaces/workers/ingest_knowledge_main.py` — the composition root:
  loads documents from Postgres, embeds + upserts into Qdrant.

### Module M22 — Neo4j population

- `domain/graph_models.py` — `AssetNode`/`UserNode`/`TechniqueNode`/
  `PlaybookNode` (synced attributes exactly per M5 §3) and
  `HasAccessToEdge`/`SeenOnEdge` (M5 §4). No `Incident` node or any
  relationship touching one — see below.
- `domain/graph_ports.py` — `GraphStore`: batch upserts, one call per
  node/edge type, plus `ensure_constraints()`.
- `application/sync_graph.py` — `SyncGraphUseCase`: constraints, then every
  node type, then every edge type (edges reference nodes by key).
- `infrastructure/neo4j_adapter.py` — `Neo4jGraphStore`, the only concrete
  `GraphStore` and the only module in this codebase permitted to import the
  `neo4j` driver. One `UNWIND`-based `MERGE` Cypher query per batch method.
  Edge upserts `MATCH` (not `MERGE`) their endpoints — a missing endpoint
  skips that one edge rather than silently creating a bare node.
- `infrastructure/graph_data_loaders.py` — node loaders reuse M18/M19/M21's
  Postgres tables directly. The two edge loaders are the interesting part:
  real SQL aggregation over `normalized_events` (M17), resolving user/asset
  identity with the *exact same priority*
  `BuildContextUseCase` uses (`actor.user_id` → `actor.username`;
  `device.hostname` → `actor.account_id`) — the graph and the Context Engine
  agree on what "this event's user/asset" means, computed independently but
  from the same rule.
- `interfaces/workers/sync_graph_main.py` — the composition root.

#### `Incident` nodes: deliberately absent, same call as M20

`docs/architecture/05-neo4j-schema.md` §4 defines six relationship types
touching an `Incident` node (`INVOLVES_ASSET`, `INVOLVES_USER`,
`INVOLVES_OBSERVABLE`, `MAPPED_TO`, `SIMILAR_TO`, `HANDLED_WITH`) — none of
them populated here, because the `incidents` Postgres table (M4) has no
writer until Module M24's agents create the first row. This is the same
"don't populate a node/relationship type nothing produces yet" call M20
made for `HistoricalContext`'s incident fields, applied consistently one
layer over. `ensure_constraints()` still creates `incident_id_unique` — a
constraint on an empty label is harmless declarative schema setup, not data
population.

What *is* populated here — `HAS_ACCESS_TO` and `SEEN_ON` — needed no
`Incident` node at all: both are computed directly from real
`normalized_events` history, which already exists in volume from every
module since M17.

### Module M23 — Memory Manager

- `domain/retrieval_models.py` — `CollectionName`, `RetrievedDocument`
  (matches M6 §6's `{text, score, payload, source_ref}` exactly),
  `BlastRadiusNode`/`CampaignMatch`/`StructuralSimilarityMatch` (match M5
  §5's three example queries, in the same order they're defined there).
- `domain/ports.py` — `VectorStore` gains `search()`, the read half of
  `retrieve()`: takes an already-embedded query vector, never raw text —
  embedding stays a strictly application-layer concern, symmetric with how
  `IngestKnowledgeDocsUseCase` already keeps it out of the write-side port.
- `domain/graph_ports.py` — `GraphStore` gains `blast_radius`/
  `campaign_by_observable`/`structural_similarity`.
- `application/memory_manager.py` — `MemoryManagerService`: `retrieve()`
  embeds the query then searches; the three graph methods delegate
  directly. Depends only on `EmbeddingService`/`VectorStore`/`GraphStore` —
  Module M24's agents will depend on *this* class's surface exclusively,
  never on those ports directly and never on `qdrant_client`/`neo4j` at all.
- `infrastructure/qdrant_adapter.py` — `QdrantVectorStore.search()`:
  translates a plain `{field: value}` filters dict into a Qdrant
  `Filter`/`FieldCondition`/`MatchValue` — for a keyword-array payload field
  like `mitre_techniques`, `MatchValue` against it means "array contains
  this value," exactly the filter semantics M6 §3 implies.
- `infrastructure/neo4j_adapter.py` — the three read methods run M5 §5's
  Cypher verbatim; no query logic invented here beyond mapping result rows
  onto the typed dataclasses above.
- `interfaces/workers/demo_retrieve_main.py` — the composition root: real
  semantic queries against `knowledge_docs`, plus a real `blast_radius`
  call against a real seeded asset (0 results, honestly, until M24).

#### The three graph-read queries are implemented and query-tested now, exercised on real data later

All three of `blast_radius`/`campaign_by_observable`/`structural_similarity`
traverse through `Incident` nodes, which don't exist in the real pipeline
yet (same M22 gap, one layer up). Rather than leave the query logic
unverified until M24, `tests/integration/test_neo4j_read_queries_live.py`
builds the *minimal* synthetic `Incident`/`INVOLVES_*`/`MAPPED_TO` fixture
each query needs directly via raw Cypher and proves the Cypher itself is
correct — honestly separate from proving it against real incidents, which
is M24's job once those exist. A fourth test in that file confirms
`blast_radius` against a *real* M18 seed asset returns `()`, not an error —
the accurate current-state answer, not a stub.

## The BGE-vs-Google-embeddings decision, re-confirmed with a concrete reason

`docs/architecture/06-qdrant-design.md` §1 flagged this as "worth a final
sanity check when Module M21 actually wires up ingestion." The check: as of
this module, the user still has not provided `GOOGLE_API_KEY` ("at a later
stage," per M11) — choosing Google's embedding API now would mean ingestion
simply couldn't run today, breaking this project's "validate live" discipline
for the first time in 21 modules. BGE self-hosted needs no key and was fully
tested against real infrastructure the same day it was written. Kept as
documented.

## A real Docker image-size bug, caught and fixed before it shipped

The first build with `sentence-transformers` added came out to **8.68GB** —
`torch`'s default PyPI wheel bundles NVIDIA CUDA libraries even on this
CPU-only image. Fixed in `Dockerfile` by installing the CPU-only wheel from
PyTorch's own index (`--index-url https://download.pytorch.org/whl/cpu`)
*before* the rest of the dependencies, so `sentence-transformers`' later
resolution finds torch already satisfied and never touches the GPU build.

## A real dependency-direction decision, settled empirically, not assumed

`interfaces/workers/ingest_knowledge_main.py` (this module's composition
root) needs to import `knowledge.infrastructure.qdrant_adapter` to wire the
real `QdrantVectorStore` — the same pattern every other worker in this
codebase already uses for its own infrastructure. Running `lint-imports`
against the original contract (`soc_platform.interfaces` blanket-forbidden)
confirmed empirically that import-linter's `forbidden` contract type checks
the *full transitive* import graph, not just direct imports — so this
composition-root wiring broke it. Fixed by scoping the contract to
`interfaces.api` specifically (the actual request-handling delivery
mechanism CLAUDE.md's "agents never access Qdrant or Neo4j directly" rule is
about) rather than the whole `interfaces` package — see the detailed
reasoning in `pyproject.toml`'s `[tool.importlinter]` comment. `workers/`
composition roots keep wiring concrete infrastructure directly, exactly as
established since Module M12.

## Validated

305 backend tests pass (27 new: chunking, `DocumentChunk`/`SourceDocument`
value tests, `IngestKnowledgeDocsUseCase` unit tests against fakes, a
seed-content-vs-MITRE-reference consistency guard, and live Postgres +
**real Qdrant** integration tests — including one that loads an actual BGE
model and asserts a real 384-dim point lands with the right payload), ruff
clean, import-linter `KEPT` (135 files/477 deps).

Ran the real pipeline end to end: generated and loaded the seed data (5
playbooks, 1 policy, alongside M18/M19's assets/users/MITRE techniques),
then ran `ingest_knowledge_main.py` for real — 28 documents, 28 chunks
(everything currently seeded is short enough to be one chunk each; the
overlap logic itself is unit-tested separately against longer text),
`knowledge_docs` created with 384-dim cosine vectors and payload indexes.
Confirmed the collection has 30 real points via Qdrant's own API. Then went
one step further than shape-checking: ran 4 real semantic queries against
the live collection (embedding the query with the same BGE model, no
keyword matching involved) — every one of "someone is guessing passwords
repeatedly," "logged in from a country they've never visited," "disabled
audit logs to hide tracks," and "suspicious PowerShell connecting to a
remote server" correctly retrieved its matching playbook as the top hit,
scores 0.72-0.79 cosine similarity — proof this pipeline's actual retrieval
quality is real, not just that vectors of the right shape landed in the
right place.

Also caught and fixed two real infrastructure issues before they could
compound: (1) the first image build with `sentence-transformers` came out to
8.68GB because `torch`'s default PyPI wheel bundles NVIDIA CUDA libraries
even on this CPU-only box — fixed via the CPU-only wheel index, bringing the
image down to 1.96GB; (2) `qdrant-client`'s unpinned floor resolved to
1.19.0 against the deployed `v1.11.0` server, which the client itself warns
is an unsupported combination — pinned to `<1.12`.

## M22 validated

315 backend tests pass (10 new: `SyncGraphUseCase` unit tests against a
fake, and live integration tests against a **real Neo4j** — idempotent node
upserts, edge upserts that correctly skip missing endpoints rather than
fabricating bare nodes, and the derivation queries run against real
Postgres data), ruff clean, import-linter `KEPT` (142 files/508 deps).

Ran `sync_graph_main.py` for real: loaded 37 assets, 18 users, 18
techniques, and 11 playbooks from Postgres (real seed data plus
accumulated test residue, same pattern as every prior module's dev-DB
sharing), and — the part worth verifying by hand — **derived 71
`HAS_ACCESS_TO` edges and 201 `SEEN_ON` edges from real `normalized_events`
history**, not asserted data. Confirmed directly via `cypher-shell`, not
just via the CLI's own summary line: `AIDA1J2ALVAREZ` (the real seed user
`j.alvarez`) has genuine `HAS_ACCESS_TO` edges to 8 different real assets
spanning every criticality tier, each with a real `since` timestamp pulled
from actual event history; `prod-db-01.corp.local` has a `SEEN_ON` edge to
`185.220.101.47` — one of `generator/infrastructure/fixtures.py`'s own
known-C2 IPs — with real `first_seen`/`last_seen` timestamps. This is a
real, queryable blast-radius graph built from this project's own event
history, not a schema with no data behind it.

## M23 validated

327 backend tests pass (12 new: `MemoryManagerService` unit tests against
fakes covering `retrieve()`'s embed-then-search flow and all three graph
delegations, live-Qdrant retrieval tests through the real gateway, and
live-Neo4j tests proving the three M5 §5 queries' Cypher against synthetic
fixtures), ruff clean, import-linter `KEPT` (145 files/532 deps).

Ran `demo_retrieve_main.py` for real, through the actual
`MemoryManagerService` — not the ad hoc validation script M21 used before
this gateway existed: the same 4 semantic queries from M21's own validation
("someone is guessing passwords repeatedly," "logged in from a country
they've never visited," "disabled audit logs to hide tracks," "suspicious
PowerShell connecting to a remote server") again correctly retrieved their
matching playbook as the top hit (0.72-0.79 cosine), now proven through the
class agents will actually call rather than a direct `qdrant_client` script.
`blast_radius("prod-db-01.corp.local")` correctly returned 0 results — the
honest current-state answer confirmed live, not assumed, matching what
`test_neo4j_read_queries_live.py`'s synthetic-fixture tests already proved
about the query logic itself in isolation.

**Post-M23 fix (found during Module M24's validation):**
`test_campaign_by_observable_finds_the_incident_that_involves_it` had a
real flaky-test bug — its per-run IP was drawn from only 250 possible
values (`hash(marker) % 250`), `MERGE`d onto a shared `Observable` node
that persists across every suite run against the live dev Neo4j instance,
so a collision with an earlier run's leftover data was inevitable given
enough repeated runs. Fixed by widening to a `hashlib.sha256`-derived
2-octet space (62500 values); see `agents/README.md`'s "M24 validated"
section for the full story.
