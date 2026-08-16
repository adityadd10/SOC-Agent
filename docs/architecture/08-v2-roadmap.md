# 08 — v2 Roadmap

Status: planning doc, Module M37 — the last module on `STATE.md`'s list. Unlike `01`–`07`,
this doc doesn't fix a shape for code written in the same session; it's the honest
inventory of everything v1 deliberately deferred, written down in one place instead of
scattered across thirty-odd module docstrings, so a future session (or a different
engineer entirely) can pick any item here up without first re-deriving *why* it was cut
and *what seam it already has* to extend into.

Every item below was flagged as v2 scope by name, in writing, at the moment it was cut —
by `CLAUDE.md`'s original scope section, by `01-system-architecture.md` §6, or by a
module's own docstring. This doc doesn't introduce new deferrals; it collects the ones
already made and turns them into a sequenced plan. Where a source is cited inline
(`file:line`-style), that's the primary evidence the deferral was real and considered,
not invented for this document.

## 1. What v1 actually is, as of M36

Worth stating plainly before listing what's missing: six of the nine agent nodes are
real (Parser, Correlation, MITRE Mapping, Risk Assessment, Decision, Report), all four
v1 dashboard views are real and wired to live data, the full pipeline has been run
against real infrastructure dozens of times across modules, and Module M36 produced a
real accuracy measurement (90.9% precision / 62.5% recall / 74.1% F1 on a 24-sample
labeled subset) — not a projection. 462 backend tests and 24 frontend tests pass. This
roadmap is about what's *next*, not a list of things that don't work.

## 2. The three remaining v2 agent nodes

All three already have a fixed input/output contract wired into the compiled graph as a
pass-through (`agents/domain/node_results.py`) — Module M24's own rule was "stub
interfaces are defined now, not skipped entirely," specifically so v2 adds an
implementation behind an existing seam instead of restructuring the graph
(`01-system-architecture.md` §3: *"v2 adds an implementation behind an existing seam
instead of restructuring the graph"*). Building any one of these means editing exactly
one node file (`agents/application/nodes/{threat_intel,investigation,explanation}.py`)
and its `make_run()` wiring in `agents/application/graph.py` — nothing upstream or
downstream changes shape.

### 2.1 Threat Intelligence node

**Current v1 stub**: always returns an empty verdict set at fixed confidence 0.5.
**What it would add**: Context Engine (Layer 4, M19) already supplies a *baseline* TI
lookup — a single known-bad/unknown/known-good verdict per observable, from a mocked
feed. This node would deepen that with LLM-driven correlation across *multiple*
observables at once (does this IP, this domain, and this file hash together tell a more
specific story than any one of them alone?), and would be the natural place to swap the
mocked `MockThreatIntelService`/`MockGeoIpService` (M19) for a real paid feed —
the mock's own docstring already frames this as "mechanism real now, data source
upgradeable later," the same pattern M37 generally continues rather than invents.
**Depends on**: a real TI feed subscription (external, not a code dependency).

### 2.2 Investigation node

**Current v1 stub**: pass-through, contributes no additional evidence, fixed confidence
0.5. **What it would add**: deeper, multi-hop evidence gathering for ambiguous cases —
e.g. if Correlation's blast-radius query finds a suspicious neighbor, Investigation
would be the node that goes one hop further (what did *that* neighbor touch?) before
Risk Assessment has to score with incomplete context. **Depends on**: nothing new — it
would call the same `MemoryManagerService` (M23) Correlation already uses, just with a
different, deeper query shape.

### 2.3 Explanation node

**Current v1 stub**: a fixed, templated one-line narrative at fixed confidence 0.5.
**What it would add**: a dedicated LLM narrative pass, separate from the Report Agent's
own narrative — the architecture's original intent (`01-system-architecture.md` §3) was
two distinct audiences: Explanation writing a shorter, decision-focused line consumed
*inside* the graph (e.g. surfaced in the Decision node's own reasoning), Report writing
the long-form analyst-facing document. In v1, Report's narrative absorbed both jobs
since building two overlapping LLM narrative passes wasn't worth a second real Gemma
call per event until real usage volume justifies the extra cost. **Depends on**:
nothing new — same `LlmClient` port every other node already uses.

## 3. Endpoints `07-kafka-api-contract.md` §4 named but no module built

| Endpoint | Why it's still open |
|---|---|
| `GET /api/v1/incidents/{id}/report` | The report's content already rides inside `GET /api/v1/incidents/{id}`'s response (M31) — a dedicated endpoint only earns its keep once something needs the report *without* the rest of the detail payload (e.g. a printable/exportable report view). No consumer has needed that split yet. |
| `GET /api/v1/assets` | Reference data for the dashboard — an asset picker/filter dropdown, most likely. No v1 view needed one; all four shipped views filter by fields already on `IncidentSummary`. |
| `GET /api/v1/analytics/metrics` | Explicitly deferred by M36 itself (see `evaluation/README.md`) — no dashboard view exists to call it yet (`analytics/` stays v2-reserved, §4 below), and `04-postgres-schema.md`'s 15-table list never designed an `evaluation_runs` table to serve it *live* from rather than a static JSON file. Building either now would be scope nothing asked for. |
| `GET /api/v1/events` | A raw/normalized event browser — explicitly a "dev/debugging aid, not analyst-facing" per `07-kafka-api-contract.md`'s own table. Useful for whoever operates this platform, not for the SOC analyst persona the four v1 views serve. |
| `POST /api/v1/knowledge/search` | Marked v2 from the start (`07-kafka-api-contract.md` §4: *"endpoint reserved, not implemented"*) — direct semantic search over `knowledge_docs`/`incident_history`, for an analyst who wants to search playbooks/past incidents directly rather than only seeing what one incident's agents happened to retrieve. |

None of these need new architecture — every one is a straightforward new router file
following the exact pattern `interfaces/api/routers/{incidents,mitre}.py` already
establish (a thin router, a repository method if new data access is needed, the
`envelope()` helper for the response shape).

## 4. The three remaining v2 dashboard views

`02-folder-structure.md` §4 reserved these folders (unrouted, empty) from Module M10
onward — the frontend equivalent of the agent stubs' "seam exists, implementation
doesn't" pattern.

- **`knowledge-search/`** — a search box over `POST /api/v1/knowledge/search` (§3
  above), letting an analyst query playbooks and past-incident history directly instead
  of only seeing what one incident's own agent run retrieved.
- **`analytics/`** — renders `GET /api/v1/analytics/metrics` (§3 above): the
  precision/recall/F1/suppression/latency/cost numbers M36's harness already knows how
  to compute, shown as a real dashboard rather than a JSON file an operator has to read
  by hand. Building this view is what would finally justify building the endpoint it's
  currently blocked on.
- **`threat-intel/`** — a dedicated view onto the Threat Intelligence node's output
  (§2.1) once that node is real — verdicts across recent incidents, indicator
  reputation trends, that kind of view. Blocked on §2.1 landing first; building the
  frontend before the node exists would mean rendering data that doesn't exist yet.

## 5. Platform hardening deferred to v2

Smaller, more surgical items — each named explicitly, in writing, at the point it was
cut, rather than discovered as a gap now:

- **Full IAM/RBAC for the platform's own admin surface.** v1 protects every
  `/api/v1/*` route with one shared API key (`interfaces/api/security.py`,
  `07-kafka-api-contract.md` §3: *"full IAM/RBAC for the platform itself is v2"*).
  This is about the platform's *own* login/permissions, distinct from the IAM
  enrichment data Layer 4 already consumes about the monitored environment.
- **Real per-analyst permission model.** `human_approvals.analyst_id` is free text in
  v1 (`04-postgres-schema.md` §3: *"full analyst/user-account model is v2"*), and
  Layer 7's `check_permission` rule enforces only asset-identification, not
  who-may-approve-what — there's no role concept yet for it to check against.
- **Policy config loader.** `validation/domain/policy.py`'s constants (the Tier-0
  suppress rule, the per-action confidence floors) are real Python code today —
  `validation/README.md`'s own words: *"mechanism real now, data moving to an
  editable, non-code source later"* (the same pattern M19's mock TI/GeoIP services
  used). `validation/infrastructure/` doesn't exist yet because there's nothing to
  load from yet, not because it was forgotten.
- **`synthetic_ground_truth` enforced by a Postgres grant, not just code discipline.**
  Today only `generator/infrastructure` and the M36 evaluation harness's read path
  reference the column — enforced by the fact that no other code references it plus a
  comment on the column (`04-postgres-schema.md` §4). A real hardening step moves it to
  a separate table with its own restricted DB role, so the boundary is enforced by
  Postgres itself.
- **`incident_events` and `analyst_notes` tables.** Both are real tables in the M4
  schema with no writer yet — `incident_events` needs a module that links a
  specific *triggering* normalized event to its resulting incident row (today the
  link only exists implicitly, through the UCSO snapshot); `analyst_notes` needs a
  free-text notes field on the approve/override flow, deliberately out of M31's own
  stated scope.
- **`audit_log` table.** Present in the M4 schema (part of what M4 called "the audit
  backbone" alongside `agent_run_steps`), never migrated or written to — `agent_run_steps`
  ended up carrying the entire audit-trail job for agent runs specifically;
  `audit_log` would be the platform-wide log (approvals, config changes, auth
  failures) nothing currently writes.
- **Per-node token/cost tracking in `agent_run_steps`.** M36 added real usage
  tracking (`GemmaClient.last_usage`) and a run-level accumulator
  (`UsageTrackingLlmClient`) — but only for the evaluation harness's own aggregate
  "cost" metric. `agent_run_steps.tokens`/`.cost_usd` (`incidents/application/
  persist_agent_run.py`) are still always `None` for real production incidents; wiring
  M36's same usage side-channel into the real persisted trace is a small, mechanical
  follow-up, deliberately not bundled into M36 itself since evaluation and production
  persistence are two different call paths.
- **`MemoryManagerService.structural_similarity()` has no caller.** Built and tested
  live in M23; Correlation (M26) deliberately doesn't call it because it needs an
  *already-persisted* incident id to compare against, and Correlation runs before this
  event's own incident exists — flagged at the time as *"a real, structural gap for
  whichever future module first persists incidents."* M31 (the module that finally
  does persist incidents) never closed this loop. A real v2 fix: a second Correlation
  pass, or a dedicated post-persistence step, that calls `structural_similarity()`
  against the incident that was *just* written and republishes an updated correlation
  finding if a strong match turns up.
- **Analyst-override feedback loop, half-closed.** `feedback_events.applied_to_knowledge`
  is written as `False` on every override and never flipped to `True` by anything —
  the record CLAUDE.md's *"every analyst override feeds back into knowledge"* rule
  requires exists, but the consumer that actually writes the correction back through
  the Memory Manager (e.g. adjusting a playbook's Qdrant embedding, or writing a
  `SIMILAR_TO`/override edge in Neo4j) was never built. This is arguably the single
  highest-value v2 module: it's the one piece that would make the platform measurably
  improve from its own history rather than reasoning identically on day 400 as on day 1.

## 6. Scale-out plan

v1's `docker-compose.yml` is sized for a laptop on purpose
(`01-system-architecture.md` §5: *"demo-scale, not throughput-scale, infrastructure"*)
— but every piece was shaped to scale without a rewrite, per `02-folder-structure.md`'s
own decision to build a **modular monolith now, decomposable into real microservices
later**. This section is what "decomposable" cashes out to.

```mermaid
flowchart LR
  subgraph today["v1 — one machine"]
    direction TB
    API["backend-api\n(Context Engine + Memory Manager +\nLangGraph Orchestrator + Validation + REST)"]
    NORM1["normalization-worker\n(1 replica)"]
  end
  subgraph later["v2 — decomposed"]
    direction TB
    RESTv2["REST/WS API\n(thin — reads Postgres/Redis only)"]
    ORCH["Agent Orchestrator\n(worker pool, consumes normalized.events)"]
    CTXv2["Context Engine service"]
    NORM2["normalization-worker\n(N replicas, same consumer group)"]
  end
  today -. "same Protocols/DI seams,\nno interface rewrite" .-> later
```

- **Split `backend-api` along its existing seams, not new ones.** Context Engine,
  Memory Manager, the LangGraph Orchestrator, and Validation already talk to each
  other through typed Protocols and dependency injection, never direct framework
  coupling — that's precisely what lets them become separate processes later,
  communicating over HTTP/gRPC instead of an in-process call, without touching their
  own internal logic.
- **Run the agent pipeline as a worker pool, not inline with the request.** v1 runs one
  event through the graph synchronously (`PersistAgentRunUseCase.run()`, called
  directly by a demo script or, eventually, a request handler). Real ingestion volume
  needs a pool of workers consuming `normalized.events` off Kafka and running graph
  executions concurrently — bounded by whatever the configured LLM provider's real
  rate limit is, which today (a free-tier Gemma key) is the actual ceiling, not code.
- **Postgres**: connection pooling (pgbouncer) once concurrent workers multiply
  session count; read replicas for the dashboard's read-heavy queries (list/detail/
  heatmap) so they never compete with the write-heavy persist path; time-based
  partitioning of `agent_run_steps`/`incidents` once retention makes single-table scans
  slow.
- **Kafka**: already partitioned per source (`07-kafka-api-contract.md` §1) — scaling
  out is adding brokers and increasing `normalization-worker` replicas within the
  existing `normalization-group` consumer group, which needs zero code changes, only
  more containers.
- **Qdrant / Neo4j**: both run single-node in v1. Qdrant supports real sharding/
  clustering once the collection is orders of magnitude bigger than today's low
  thousands of points (`06-qdrant-design.md` §5 already named this as the deferred
  half of its own indexing decision); Neo4j's causal clustering would scale read
  throughput for blast-radius/campaign queries under real concurrent load.
- **Exercise the LLM provider abstraction with a real second provider.**
  `agents/domain/ports.py::LlmClient` is already provider-abstracted — `GemmaClient` is
  simply the only implementation that exists. v2's real work is adding a second one (a
  paid tier, or a different vendor entirely) and a router/fallback between them, which
  is what actually proves the abstraction was worth building rather than a diagram-only
  promise.
- **Real ingestion, not only the synthetic generator.** Every real connector — AWS
  CloudTrail via S3/EventBridge, Azure Activity Log via Event Hub, GCP Audit Log via
  Pub/Sub, a real host-agent forwarder for Windows/Linux, plus genuinely new EDR
  telemetry (`01-system-architecture.md` §6 names this explicitly) — publishes onto the
  exact same `raw.*` Kafka topics the synthetic generator already targets
  (`07-kafka-api-contract.md` §1), so normalization and everything downstream needs
  zero changes to accept real traffic instead of generated traffic.
- **Observability.** Prometheus/Grafana on top of the `/metrics` stub M9 already
  scaffolded (`01-system-architecture.md` §5: *"structured logging + a basic `/metrics`
  endpoint stub... so the seam exists without spending a module on Grafana dashboards
  that don't change the core architectural story"*).

## 7. Suggested build order, if this roadmap is picked back up

Not a hard dependency graph — most items are independent — but a few real orderings
are worth respecting:

1. **The feedback write-back consumer (§5)** first, if only one v2 item gets built —
   it's the one CLAUDE.md names as a non-negotiable principle that's currently only
   half-true, and it needs no new agent node or endpoint to start on.
2. **Threat Intelligence node (§2.1)** before the **Threat Intelligence dashboard view
   (§4)** — the view has nothing real to render otherwise.
3. **`GET /api/v1/analytics/metrics` (§3)** before the **Analytics view (§4)** — same
   reasoning, and by then M36's harness already knows exactly what shape the numbers
   are in.
4. **Per-node token/cost tracking (§5)** is cheap and independent — reasonable to do
   any time, including before any of the above, since it's a small, mechanical
   extension of work M36 already did.
5. **Scale-out (§6)** is the one category that's genuinely load-bearing on the others —
   there's little reason to decompose `backend-api` into services before there's a
   second agent node or a real ingestion source generating enough volume to need it.

## 8. Closing note

This is the 38th and final module on `STATE.md`'s list. Every module from M0 through
M36 is done and was validated against real, running infrastructure before being marked
so — not one was marked done on the strength of code that merely looked correct. This
document is the honest record of what comes after, written the same way every other
module's "what's deferred and why" note was: in the open, at the moment the decision
was made, not rediscovered later as a surprise.
