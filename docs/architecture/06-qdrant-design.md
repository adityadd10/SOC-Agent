# 06 — Qdrant Collection Design

Status: v1 design. Qdrant answers the question Neo4j (M5) doesn't: "what existing
knowledge is *semantically* relevant to this situation," as opposed to "what's
structurally connected to it." Both are checked for correlation and investigation;
they're complementary, not redundant (M5 §5).

## 1. Embedding model — a decision M1/CLAUDE.md left open

`CLAUDE.md` fixes the reasoning LLM as Gemma-only (via Google AI Studio's
Gemini API), but that decision is about generation, not embeddings. Unlike the
original Claude-only framing this doc was written under, Google's API *does*
also serve embedding models (e.g. `text-embedding-004`) under that same key —
so, updated from the original reasoning here, using it would no longer add a
second provider the way OpenAI embeddings would have. That weakens the
strongest argument for self-hosting, but the rest still holds:

**Decision: BGE (`bge-small-en-v1.5`, 384-dim), self-hosted via
`sentence-transformers`, still preferred over a Google-hosted embedding API.**

| | BGE, self-hosted | Google embedding API |
|---|---|---|
| Same provider/key as the LLM | N/A — no provider needed | Yes, now that Gemma is accessed via Google |
| Runs offline / no external call per chunk | Yes | No |
| Fits "no real cloud accounts" ethos | Yes | Neutral |
| Rate limits to manage during ingestion (M21) | None | Shared with the LLM's own quota |
| Quality ceiling | Good, not best-in-class | Likely higher |
| Cost at 3-day build pace | Free, CPU-only inference fine at this data volume | Small but nonzero |

Kept as BGE for v1 mainly for the offline/no-shared-rate-limit argument, not
the original "avoid a second provider" one, which no longer applies now that
Gemma and a Google embedding model would share one key. Worth a final sanity
check when Module M21 actually wires up ingestion — if BGE's setup friction
turns out to cost more time than it saves, switching to Google's embedding API
is a config change behind the same retrieval contract (§6), not a redesign.

`bge-small-en-v1.5` (384 dimensions) over `bge-base-en-v1.5` (768 dimensions)
specifically for v1: faster CPU inference on a laptop docker-compose stack, and at
this project's document volume (hundreds to low thousands of chunks, not millions)
the quality gap versus `bge-base` doesn't change retrieval outcomes enough to be
worth the extra compute. Swapping to `bge-base` or an OpenAI embedding later is a
config change (embedding dimension + re-index), not a redesign — the collections
below are defined independent of which model fills the vectors.

**Distance metric: cosine** — the standard, correct choice for BGE embeddings,
which are trained/normalized for cosine similarity.

## 2. Two collections, not one per document type

**Decision: `knowledge_docs` and `incident_history`, distinguished by lifecycle, not
by trying to give every content type its own collection.**

A collection-per-type layout (separate `playbooks`, `policies`, `mitre_docs`,
`analyst_notes` collections) was the first instinct, and it's wrong for this
project's scale: each Qdrant collection carries its own index/replication overhead,
and the actual retrieval need is almost always "top-k relevant regardless of exact
type, optionally filtered" — which a payload field handles without collection
proliferation. The split that *does* matter is lifecycle:

- **`knowledge_docs`** — curated, human-authored or MITRE-reference content:
  playbooks, policies, MITRE technique descriptions, analyst notes. Relatively
  static; updated deliberately, not continuously.
- **`incident_history`** — system-generated content: past incident reports (the
  Report Agent's own outputs). Grows continuously — every completed investigation
  appends to it — and its dominant query pattern ("find past incidents similar to
  the one being investigated right now, using the in-progress incident's own
  summary as the query vector") is different enough from "find the playbook
  relevant to this MITRE technique" to justify keeping it structurally separate,
  even though both are just vector search under the hood.

## 3. `knowledge_docs` collection

| Field | Type | Notes |
|---|---|---|
| Vector | float[384] | BGE embedding of `chunk_text` |
| `doc_id` | keyword (payload) | |
| `doc_type` | keyword (payload) | `playbook`\|`policy`\|`mitre_technique`\|`analyst_note` — the field that replaces having 4 separate collections |
| `title` | text (payload) | |
| `chunk_index` | integer (payload) | position within the source document |
| `chunk_text` | text (payload) | stored alongside the vector so a hit returns directly usable text, no round-trip to Postgres needed for the common case |
| `source_ref` | keyword (payload) | FK back to `playbooks.id` / `policies.id` / `mitre_techniques.id` / `analyst_notes.id` in Postgres (M4) — the row of record if more than the chunk is needed |
| `mitre_techniques` | keyword[] (payload) | for technique-filtered retrieval |
| `is_active` | bool (payload) | inactive/superseded playbooks and policies stay retrievable-but-deprioritized rather than deleted, matching the audit principle that nothing meaningful just disappears |
| `version` | integer (payload) | |

**Chunking rule (v1):** fixed-size, ~400-token chunks with ~50-token overlap,
computed at ingestion (Module M21). Not section-aware, not semantic chunking — a
deterministic, simple rule is the right amount of engineering for v1's document
volume; smarter chunking is a retrieval-quality lever to pull later if evaluation
(M36) shows it's the bottleneck, not something to guess is needed up front.

## 4. `incident_history` collection

| Field | Type | Notes |
|---|---|---|
| Vector | float[384] | BGE embedding of `chunk_text` |
| `incident_id` | keyword (payload) | FK → `incidents.id` (M4) |
| `chunk_type` | keyword (payload) | `summary`\|`full_report`\|`analyst_note` |
| `chunk_text` | text (payload) | |
| `risk_score` | float (payload) | enables "similar AND high-risk" filtered queries |
| `mitre_techniques` | keyword[] (payload) | |
| `resolution` | keyword (payload) | `confirmed_malicious`\|`false_positive`\|`suppressed`\|`unresolved` — critical filter: correlating against confirmed-malicious history is a different, more trustworthy signal than correlating against everything indiscriminately |
| `created_at` | datetime (payload) | |

Write path: every completed `Report` (M4's `reports` table) gets chunked and
upserted here immediately after generation, via the Memory Manager's write API —
same symmetric-gateway rule established in M5 §2. This is the concrete mechanism
behind "every analyst override improves future investigations": an override changes
`resolution` on the corresponding point (or a re-embedding if the correction changes
the narrative materially), so the next similar incident's retrieval reflects the
correction.

## 5. Indexing and scale notes

Default Qdrant HNSW configuration is sufficient at v1's document volume (low
thousands of points across both collections). Payload indexes are added on
`doc_type`, `mitre_techniques`, and `resolution` (the fields filtered on every
retrieval call) so filtered search doesn't degrade to a full scan even at v1 scale —
this is cheap to do now and wrong to skip, unlike HNSW `ef_construct`/`m` tuning,
which genuinely doesn't matter until the collection is orders of magnitude larger
and is explicitly deferred to the v2 scale-out notes (M37).

## 6. Retrieval contract exposed to agents

Agents never see Qdrant's API — only `knowledge/domain`'s port:

```
retrieve(
  query: str,
  collection: "knowledge_docs" | "incident_history",
  filters: dict | None,
  top_k: int = 5,
) -> list[RetrievedDocument]   # {text, score, payload, source_ref}
```

One typed method, two collection names as an enum-like literal, filters passed
through as a plain dict validated against each collection's payload schema above.
This is the concrete shape referenced by M1's "internal REST" label and M2's
dependency-direction rule — narrow enough that an agent literally cannot express a
query Qdrant wasn't meant to answer.
