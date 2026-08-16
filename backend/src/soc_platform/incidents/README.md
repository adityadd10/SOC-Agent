# Incidents — System of Record (Module M31)

The bounded context docs/architecture/02-folder-structure.md describes as
"System of record — incidents, alerts, feedback, audit log — used across
modules." Every earlier module that said "no incidents table writer yet"
(M20's `HistoricalContext`, M22's Neo4j `Incident` node, M23's
`CampaignMatch`/`StructuralSimilarityMatch`) was waiting for this module —
Phase 7's six real agents (M24-M30) finally produce a completed
`AgentState` worth persisting, and M31 (Validation layer + human approval)
is the module that both validates that output (`validation/`, this
module's sibling) and turns it into a durable, queryable record an
analyst can act on through a real HTTP endpoint.

## Scope — exactly M31's stated deliverable, not the full M7 endpoint list

STATE.md's M31 row says: "policy/confidence/permission checks,
approve/override endpoint." This module builds:

- Real persistence for the 9 M4 §3 tables a completed graph run and an
  approval action actually touch: `incidents`, `agent_runs`,
  `agent_run_steps`, `risk_assessments`, `decisions`, `reports`,
  `validations`, `human_approvals`, `feedback_events`.
- `GET /api/v1/incidents/{id}` — needed to look an incident up before
  approving it, and to validate persistence live.
- `POST /api/v1/incidents/{id}/approve` — the endpoint M31 is explicitly
  named for.

**Deliberately not built**: `GET /api/v1/incidents` (list),
`/agent-trace`, `/report` as a separate endpoint, `/mitre/heatmap`,
`/assets`, `/analytics/metrics`, `/events`, `/ws/alerts` — all real M7 §4
endpoints, each belonging to the dashboard module (M32-M36) that actually
needs it, per this codebase's "the module that implements what it serves
adds the router" rule. `incident_events` and `analyst_notes` (two more
real M4 §3 tables) have no writer here either — see
`infrastructure/models.py`'s module docstring for why each is a real,
deliberate "not yet," not a forgotten table.

## What's here

- `domain/models.py` — one framework-free dataclass per table this module
  writes, plus `IncidentDetail` (a read-side aggregate, never persisted as
  its own row — what `GET /api/v1/incidents/{id}` returns).
- `domain/ports.py` — `IncidentRepository`, one aggregate port rather than
  nine table-scoped ones: a graph run's persistence is fundamentally one
  atomic write spanning six tables (`create_from_agent_run`), and an
  approval is a second, smaller atomic write spanning three
  (`record_human_approval`).
- `domain/errors.py` — `IncidentNotFoundError`, what the router turns into
  a real 404.
- `infrastructure/models.py` — SQLAlchemy ORM models matching M4 §3
  exactly. Read the module docstring's two "real bug caught live" notes
  before touching this file — both are non-obvious SQLAlchemy gotchas,
  not obvious in isolation.
- `infrastructure/repository.py` — `SqlAlchemyIncidentRepository`, the
  only concrete `IncidentRepository`.
- `application/persist_agent_run.py` — `PersistAgentRunUseCase`: runs a
  compiled graph via `astream(..., stream_mode="updates")` (confirmed
  live to yield one `{node_name: update}` item per node, even within a
  parallel superstep), capturing a genuine per-node execution trace as it
  happens, then persists the whole run and runs+persists Layer 7
  validation.
- `application/record_approval.py` — `RecordHumanApprovalUseCase`, the use
  case behind the approve endpoint.
- `interfaces/api/routers/incidents.py` — the actual FastAPI router (lives
  under `interfaces/`, not here, per the dependency-direction rule: only
  `interfaces/` may depend on FastAPI).
- `interfaces/workers/demo_persist_and_approve_main.py` — composition
  root: persists one real graph run as an incident, then prints the
  `curl` command to exercise the real HTTP endpoints against it.

## Design decisions worth stating explicitly

- **`astream`, not `ainvoke`** — confirmed empirically before writing any
  persistence code (the same "confirm the framework behavior live, don't
  assume it" discipline M21 used for import-linter's transitive-check
  behavior): `stream_mode="updates"` yields exactly one `{node_name:
  update_dict}` item per node completion, including for Parser's four
  parallel children, which each arrive as their own separate item. This
  use case replicates `AgentState`'s two `operator.add` reducers
  (`evidence_log`/`completed_nodes`) manually while accumulating its own
  running snapshot, since `astream` only ever hands back each node's own
  partial update, never LangGraph's internally-merged state.
- **Two documented approximations, not silent gaps**: `started_at`/
  `completed_at` per step use wall-clock time at the moment this use case
  receives each yielded item, not true internal per-node timing (v2 work —
  would need callback instrumentation). `tokens`/`cost_usd` are `None` for
  every node in v1: no node's `LlmClient` call currently returns usage
  metadata back to its caller.
- **Incident status is a real structural consequence of validation, not
  just a logged result**: only a `suppress` recommendation *and* every
  Layer 7 check passing closes an incident out (`status="suppressed"`);
  `escalate`/`auto_remediate_candidate`, or any failed check regardless of
  what Decision recommended, land in `pending_review` — the literal
  "route to human review regardless of what the Decision Agent
  recommended" the architecture doc's Confidence Checker describes,
  implemented as an actual state transition.

## Two real bugs, caught only by running this against the live HTTP server

Both survived the full test suite (423 tests, all using a fake repository
that never touches real `Base.metadata` or a real transaction) and both
survived the CLI demo script — only the actual `POST /approve` request
against the running `backend-api` container caught them.

1. **FK violation from implicit flush ordering.** `IncidentModel`/
   `AgentRunModel` have no ORM-level `relationship()` between them, only a
   column-level `ForeignKey` — and SQLAlchemy's autoflush ordering across
   independently-`add()`-ed, unrelated mapper instances isn't guaranteed
   to respect that. The very first live persist raised a real
   `ForeignKeyViolationError` on `agent_runs.incident_id` because the
   `incidents` INSERT hadn't actually gone out yet. Fixed by an explicit
   `await session.flush()` after adding each parent row, before adding
   anything that references it — in both `create_from_agent_run` and
   `record_human_approval`.
2. **`NoReferencedTableError` on `assets` — an import graph gap, not a
   schema bug.** `IncidentModel.primary_asset_id` references
   `ForeignKey("assets.id")`, a string SQLAlchemy resolves lazily against
   whichever tables are registered on `Base.metadata` *in this process* at
   first use. `context_engine.infrastructure.models` (where `AssetModel`
   actually lives) was never imported anywhere in the FastAPI app's own
   import graph — `platform_core/app.py` only imports routers, and no
   router before this module ever needed `context_engine`'s ORM models
   directly. The CLI demo script had passed only by coincidence: it
   imports `context_engine.infrastructure.repository` for an unrelated
   reason (building a UCSO), which happens to also register `AssetModel`.
   The first real `POST /approve` against the actual server — a fresh
   process with a different, smaller import graph — hit the gap
   immediately. Fixed at the true source, not by patching every possible
   caller: `incidents/infrastructure/models.py` (the module that
   *declares* the cross-module FK) now imports
   `context_engine.infrastructure.models` itself, for registration side
   effect — correct regardless of which composition root imports
   `incidents.infrastructure.models` first.

A third, smaller issue found the same way: bare `Numeric` columns store a
Python `float`'s exact binary value's decimal expansion verbatim
(`0.6999999999999999555910790149937383830547332763671875` for a real
`Confidence(0.7)`, seen directly via `psql`). Fixed with explicit
precision/scale (`Numeric(5,4)` for confidence-shaped columns, `Numeric
(6,2)` for 0-100 scores) — real domain constraints already fixed by
`Confidence`/`RiskScore`'s own value ranges, not arbitrary choices. Since
Alembic's `--autogenerate` doesn't detect bare-`NUMERIC`-to-`NUMERIC(p,s)`
changes (confirmed live — it produced an empty migration), the fix
migration (`d71ba0083dc3_fix_numeric_precision_m31.py`) is hand-written.

## M31 validated

423 backend tests pass (32 new: 18 checker unit tests, 7
`PersistAgentRunUseCase` tests exercised against the *real* compiled graph
in structural-only mode — no live LLM/Qdrant/Neo4j needed, since `llm=None,
memory=None` is a genuine, already-tested graph mode — with a
`FakeIncidentRepository`, and 7 `RecordHumanApprovalUseCase` tests), ruff
clean, import-linter `KEPT` (187 files/744 deps).

Ran the real pipeline end to end, through the real HTTP server, not just
the use cases directly:

1. `demo_persist_and_approve_main.py` built a real UCSO from a real recent
   `normalized_events` row, ran it through the real compiled graph (5 real
   Gemma calls), and persisted a real incident — confirmed via direct
   `psql` queries: 9 real `agent_run_steps` rows with clean confidence
   values, one `risk_assessments`/`decisions`/`reports` row each, `status
   = "pending_review"` (a real `escalate` decision).
2. `curl -H 'X-API-Key: ...' GET /api/v1/incidents/{id}` against the live
   container returned the full assembled detail — `ucso_snapshot`,
   `risk_assessment` (all 4 contributing factors), `decision`, `report`
   (narrative, evidence trail, retrieved ids), `validation` (all 4 checks
   passed) — everything traceable to the exact node that produced it.
3. `curl -X POST .../approve` with `{"action": "approve", ...}` returned
   `200`, and a follow-up `GET` confirmed `status` transitioned to
   `"resolved"`. Repeated with `{"action": "override", "reason": "..."}`
   on a second incident — also `200`, also transitioned correctly, and
   `psql` confirmed real `human_approvals`/`feedback_events` rows with the
   override reason attached.
4. `GET` on a random UUID → real `404`. `POST .../approve` with an invalid
   action string → real `400`, before any repository lookup. `GET` with no
   `X-API-Key` header → real `401`.

Every one of these was a genuine HTTP round trip against the running
`backend-api` container on its exposed port, not a `TestClient` call
against the app object in-process.

## Module M32 — Alert Stream: list endpoint, live updates, response envelope fix

Phase 8 (Dashboard)'s first module. Three additions, all in this bounded
context or its immediate neighbors:

- **A real contract violation, caught and fixed**: M31 shipped
  `GET /api/v1/incidents/{id}` and `POST .../approve` returning bare
  dicts, missing docs/architecture/07-kafka-api-contract.md §3's
  documented `{data, meta}` / `{error: {code, message, details}}`
  envelope entirely — nothing caught it because M31's own live validation
  checked status codes and field values, never the top-level shape.
  `interfaces/api/envelope.py` (new) fixes this at the shared root every
  `/api/v1/*` router now uses: `envelope()` wraps success responses, and a
  registered `HTTPException` handler reshapes every error response —
  fixed before M32's own new endpoint could compound the inconsistency.
- **`GET /api/v1/incidents`** (list) — `IncidentSummary`/
  `IncidentListFilters` (new domain types) and
  `SqlAlchemyIncidentRepository.list_incidents()` (an outer join to the
  *current* risk assessment plus a correlated-subquery join to the
  *latest* decision — decisions has no `is_current` flag the way
  risk_assessments does). M7 §4's full documented filter set (`status`,
  `min_risk_score`, `date_from/to`, `asset_id`, `mitre_technique` — the
  last one hitting the GIN index M4 §3 built for exactly this) plus
  `?page=&page_size=` pagination with a real `meta.total`.
- **`WS /ws/alerts`** (`interfaces/ws/alerts.py`, new) — subscribes to
  Redis's `incidents.updates` channel and fans out every message
  verbatim to every connected client. `IncidentEventPublisher`
  (`incidents/domain/ports.py`) is the write side —
  `RedisIncidentEventPublisher` is the only concrete implementation, and
  it's now an optional dependency of both `PersistAgentRunUseCase` and
  `RecordHumanApprovalUseCase` (`publisher: IncidentEventPublisher |
  None = None`, the same optional-DI pattern every agent node has used
  since M25), so a fresh incident *and* a status change from an approval
  both republish live. Auth travels as `?api_key=` — a browser
  `WebSocket` can't set custom handshake headers, the standard
  workaround.

### M32 validated

427 backend tests pass (4 new: publisher-wiring unit tests for both use
cases against fakes, plus one live integration test proving
`list_incidents`'s real SQL — status/min-risk-score/MITRE-technique
filters, newest-first ordering, and pagination — against real seeded rows,
not trusting the ORM query construction blind), ruff clean, import-linter
`KEPT` (192 files/769 deps).

Ran the real pipeline through the real HTTP *and* WebSocket surface:
`GET /api/v1/incidents?page=1&page_size=3` returned real `{data, meta}`
with `meta.total` correct against genuinely mixed real/test-fixture rows;
`GET`/`POST .../approve` confirmed to still return the same envelope
shape post-fix; and — the significant one — a real `websockets` client
connected to `/ws/alerts`, and a real `demo_persist_and_approve_main.py`
run (5 live Gemma calls) published a real incident whose exact
`IncidentSummary` JSON arrived at the connected client seconds later,
proving the full Postgres-write → Redis-publish → WebSocket-fan-out path
end to end, not just each piece in isolation.

## Module M32 — the frontend half

`frontend/src/entities/incident.ts` (`IncidentSummary`/
`IncidentListFilters`, typed mirrors of this module's own Python types),
`shared/api/incidents.ts` (`listIncidents`/`approveIncident`),
`shared/api/client.ts`'s new `apiFetchV1` (unwraps the `{data, meta}`
envelope in exactly one place, so no feature has to know it exists) and
`wsUrl` helper, `shared/hooks/useAlertStream.ts` (initial `GET` +
live `WS` merge, a `seenIds` ref rather than stale-closure state to know
whether a pushed update is a genuinely new incident), and the real
`AlertStreamPage.tsx` (status filter, live connection indicator, a
color-coded table) replacing M10's placeholder.

**Validated live, not just via the test suite**: 13 frontend tests pass
(8 new), typecheck/lint/build all clean — including fixing a real
`react-hooks/set-state-in-effect` lint violation from React 19's newer,
stricter hooks rules on a completely standard "reset loading/connecting
state before an effect's async work" pattern, resolved with a targeted,
justified disable comment (the same "don't contort real code around an
overly strict heuristic" call M9 made for FastAPI's `Depends()` idiom and
ruff's B008). The rebuilt `frontend` container was confirmed serving the
real transformed `AlertStreamPage.tsx`/`useAlertStream.ts` modules (real
`200`s from Vite's dev server, not a stale cached bundle) against the
live backend-api container.

## Module M33 — Incident Timeline view

The second dashboard module, and the first to render `GET
/api/v1/incidents/{id}`'s full detail response as a real UI rather than
just curling it (M31/M32 both proved that endpoint live via `curl`, never
through a browser). `docs/architecture/04-postgres-schema.md` §1 draws
this view's exact boundary in its own words: "Alert Stream = all rows;
Incident Timeline = rows that progressed past suppression." No new
backend filter shape was needed for that — `status` is already a
single-value-equality filter (M32's documented set), so "not suppressed"
is this view's own presentation concern, applied client-side over an
unfiltered list fetch rather than requesting a new backend capability one
client needs.

**One real backend addition, found while building the view, not before
it**: `IncidentDetail` (and `GET /api/v1/incidents/{id}`'s response) never
carried `human_approvals` — M31 only ever needed the *latest* risk
assessment/decision, and M32's Alert Stream never rendered per-incident
history at all, so the gap went unnoticed until a timeline view actually
needed every analyst action on an incident, oldest first, to render a
real lifecycle ("created → risk assessed → decided → validated →
approved/overridden → resolved") rather than only the latest
agent-produced state. Added: `HumanApproval` tuple field on
`IncidentDetail` (`domain/models.py`), a fourth query in
`get_detail()` (`infrastructure/repository.py`, ordered oldest-first —
proven by a live test that seeds two approvals out of chronological order
and asserts the query's own `ORDER BY` fixes it, not incidental array
order), and the corresponding `human_approvals` list in
`_detail_to_dict()` (`interfaces/api/routers/incidents.py`).

**Frontend**: `entities/incident.ts` gained `IncidentDetail` and its
nested types (`IncidentRiskAssessment`/`IncidentDecision`/
`IncidentValidation`/`IncidentHumanApproval`/`IncidentReportContent`),
typed mirrors of `_detail_to_dict()`'s real shape rather than the Python
dataclasses directly (the router reshapes fields — e.g. flattening
`Confidence`/`RiskScore` value objects to plain numbers — so the frontend
type mirrors what actually crosses the wire). `shared/api/incidents.ts`
gained `getIncidentDetail()`. `shared/hooks/useIncidentTimeline.ts` is
the list half — deliberately **not** built on `useAlertStream`'s live `WS`
merge: this is an investigative "what actually happened, in order" view,
not a live operational feed, so a plain `GET` + manual `refresh()` is the
honest shape, not a live socket this view doesn't need. `shared/ui/
incidentStyles.ts` (new) extracts the status-color/risk-band mappings
`AlertStreamPage.tsx` first defined in M32, once a second view needed the
exact same styling — one shared place to keep in sync as M34/M35 add
more incident-rendering views, not a third independently-drifting copy.
`features/incident-timeline/IncidentTimelinePage.tsx` replaces M10's
placeholder: a chronological, expandable list (suppressed incidents
filtered out) where opening a row fetches and renders that incident's
full detail as a real timeline — the narrative, the risk breakdown, the
decision reasoning, every validation check, and every human approval in
order, exactly what `get_detail()`'s new `human_approvals` field exists
to serve.

### M33 validated

428 backend tests pass (1 new: a live integration test seeding two
`human_approvals` rows out of chronological order and asserting
`get_detail()`'s query returns them oldest-first), ruff clean,
import-linter `KEPT` (192 files/769 deps, unchanged — no new module
boundaries were touched). 16 frontend tests pass (3 new: `getIncidentDetail`'s
envelope-unwrap test, and two `IncidentTimelinePage` component tests —
one proving suppressed incidents are genuinely filtered out client-side,
one proving a click fetches and renders the real detail response
including a human approval), typecheck/lint/build all clean.

Confirmed live, not just via fixtures: `GET /api/v1/incidents/{id}`
against a real M30-era incident (`prod-db-01.corp.local`, a real
brute-force scenario with 5 real Gemma calls behind it) now returns a
real, non-empty `human_approvals` array — one real `analyst-jane` approve
action — alongside the full risk/decision/report/validation detail M31
already served; `GET /api/v1/incidents?page=1&page_size=100` against the
real database showed 10 total incidents, 8 of which (`pending_review` +
`resolved`) would survive this view's client-side suppression filter, a
genuinely non-trivial timeline rather than an empty-state screenshot. The
rebuilt `frontend` container was confirmed serving the real transformed
`IncidentTimelinePage.tsx` module (a real `200` from Vite's dev server)
against the live `backend-api` container.

## Module M34 — MITRE Heatmap view

The third dashboard module, and the first to need a genuinely new
aggregation endpoint neither M31 nor M32 had reason to build:
`GET /api/v1/mitre/heatmap` (`interfaces/api/routers/mitre.py`, new —
`/api/v1/mitre/...`, not `/api/v1/incidents/...`, so it's its own router
even though it reads this module's own `incidents`/`reports` tables).
`docs/architecture/07-kafka-api-contract.md` §4's wording ("Aggregated
technique frequency, filters: date_from/to, mapped_by") is implemented
literally: `mapped_by` picks *which* technique set gets counted per
incident, and the two values genuinely query different data, not two
names for the same thing —

- **`preliminary`** (default): `incidents.preliminary_mitre_candidates`
  — Layer 4's rule-based candidates, present on every incident regardless
  of whether an agent ever ran, and already GIN-indexed for exactly this
  (`docs/architecture/04-postgres-schema.md` §3's own documented reason
  for that column existing).
- **`agent`**: `reports.content -> 'mitre_techniques'` — the MITRE
  Mapping Agent's real grounded selection (M27), only present once an
  incident has a completed report.

Both are computed with a hand-verified `jsonb_array_elements_text` unnest
+ `GROUP BY` (`SqlAlchemyIncidentRepository.mitre_heatmap()`) — checked
directly against the live database with `psql` before being wired into
SQLAlchemy, the same "prove real SQL live, don't trust the ORM
abstraction blind" discipline M31's Numeric-precision migration and
M32/M33's join queries already established. Bind params are explicitly
typed (`DateTime(timezone=True)`) rather than relying on `::`-style casts
in the raw SQL string — a repeat of M20's own documented `text()` gotcha
(a literal `::` is parsed as an *escaped colon*, not a cast) would have
been a real, avoidable regression.

The response deliberately covers the **full** ATT&CK reference set this
platform knows about (`context_engine`'s `mitre_techniques` table, seeded
in M19), `incident_count: 0` included for techniques nothing has matched
yet — a real heatmap grid needs cold cells to render at all, not just a
sparse list of hits. That enrichment (technique name/tactics) happens in
the router, joining two independent repository calls in Python, rather
than as a cross-bounded-context SQL join: the raw counts are this
module's own tables, the name/tactics are `context_engine`'s table, and
blurring that boundary in one SQL statement would blur which context owns
which data. Any counted technique id *not* in the reference set (not
expected — the MITRE Mapping Agent's own candidate pool is built from
this same reference data — but not assumed impossible) is appended with
`name: null`, `tactics: []` rather than silently dropped, and did in fact
happen live (see below): a handful of synthetic technique ids this
session's own earlier live tests had seeded showed up exactly that way,
proving the fallback path is real, not theoretical.

**Frontend**: `entities/mitre.ts` (`MitreTechniqueFrequency`,
`MitreHeatmapFilters`), `shared/api/mitre.ts` (`getMitreHeatmap`, pulling
`mappedBy`/`totalIncidents` out of `meta` since they describe the
aggregation as a whole rather than any one row), `shared/hooks/
useMitreHeatmap.ts` (plain `GET`, re-fetched on filter change — an
aggregation view, not a live feed, the same call M33 made for
`useIncidentTimeline`). `MitreHeatmapPage.tsx` replaces M10's placeholder:
a `mapped_by` toggle, optional date-range inputs, and a real
ATT&CK-navigator-style grid — techniques grouped by tactic in ATT&CK's
own kill-chain order (`context_engine`'s own hallucination-guard test
supplied the exact 14 real tactic names, reused here as the column
order), a technique with multiple tactics appearing under each of its
columns rather than arbitrarily one, heat-colored by count relative to
that response's own max (not a fixed global scale, since the platform's
incident volume will change over time).

### M34 validated

429 backend tests pass (1 new: a live integration test seeding two
incidents with deliberately different preliminary-vs-agent technique sets
and proving both `mapped_by` modes return genuinely different real
aggregated counts, plus that a `date_from` filter changes the result),
ruff clean, import-linter `KEPT` (193 files/781 deps — one new router
file, no new module boundaries). 21 frontend tests pass (5 new: envelope
unwrap/query-param/error-message tests for `getMitreHeatmap`, and two
`MitreHeatmapPage` component tests — tactic grouping with a real
zero-count cold cell, and the `mapped_by` toggle triggering a real
re-fetch).

Confirmed live against the real database: `GET
/api/v1/mitre/heatmap?mapped_by=preliminary` returned all 16 real M19
reference techniques (10 with a genuine non-zero count, 6 correctly shown
cold) plus several unknown-technique rows from this session's own earlier
live-test data — the honest "not in the reference set" fallback firing
for real, not just in a unit test; `mapped_by=agent` against the same
live data returned a visibly different set (e.g. `T1078` present under
`preliminary` with count 3, absent entirely under `agent` — no report
ever selected it as a final technique), proving the two modes are real,
independently-computed aggregations, not the same query with a renamed
label. The rebuilt `frontend` container was confirmed serving the real
transformed `MitreHeatmapPage.tsx` module against the live `backend-api`
container.

## Module M35 — Agent Reasoning trace + approve/override UI

The fourth and final v1 dashboard view, closing out Phase 8. Two real
gaps closed, not one: `GET /api/v1/incidents/{id}/agent-trace` (M7 §4's
own long-deferred endpoint, "Full agent_run_steps trail for this
incident's run(s) — powers the Agent Reasoning dashboard view") had never
been built, and `POST /api/v1/incidents/{id}/approve` (built back in M31)
had never been given a UI — `shared/api/incidents.ts`'s `approveIncident`
sat unused by any page since the module that wrote it.

**Backend**: `IncidentRepository.get_agent_trace()` (new) — a dedicated
query, not a reuse of `get_detail()`'s existing step-fetch, because this
endpoint is genuinely heavier: every step's full `input_snapshot`/
`output_snapshot`/`retrieved_documents` JSONB, which `get_detail()`
deliberately keeps out of its own response (`agent_run_step_count` only,
M31's own scoping call). Plural "run(s)" in M7's wording is honored
literally: the query fetches every `AgentRun` this incident has (v1 only
ever produces one via `create_from_agent_run`, but nothing assumes that),
each with its ordered step trail across the whole incident, not just the
latest run. Returns `None` for an unknown incident — the same honest
"not found" `get_detail()` returns, turned into a real `404` by the new
`GET /{incident_id}/agent-trace` router endpoint
(`interfaces/api/routers/incidents.py`).

**Frontend**: `entities/incident.ts` gained `AgentTrace`/
`AgentRunSummary`/`AgentRunStepTrace`; `shared/api/incidents.ts` gained
`getAgentTrace()`; `shared/hooks/useAgentTrace.ts` fetches
`getIncidentDetail()` and `getAgentTrace()` together for whichever
incident is selected (the view genuinely needs both — status/decision
context alongside the full trace) and exposes a `reload()` so a
successful approve/override action refreshes the same panel without a
page reload. `AgentReasoningPage.tsx` replaces M10's placeholder: a
left-hand incident picker (reusing M33's `useIncidentTimeline` — the same
"past suppression" set is exactly the set an analyst would ever act on),
a right-hand reasoning trace (one expandable card per node: confidence,
token/cost, evidence bullets, and raw input/output JSON behind
`<details>` so the full audit trail is present but not overwhelming by
default), and a real approve/override form wired to `approveIncident()`
— on success, both the trace panel and the incident list refresh, so a
status change (e.g. `pending_review` → `resolved`) is visible immediately
without a manual reload.

**A real test-authoring bug caught before it shipped, not a production
one**: the first draft of the approve-then-reload component test queued
`mockResolvedValueOnce` responses in the order the test *assumed* the
resulting fetches would fire in — but `reload()` (from `useAgentTrace`)
and `refresh()` (from `useIncidentTimeline`) are two different hooks'
effects firing off one shared re-render, and React runs effects in the
order their owning hooks were *called*, not the order this test guessed;
the mismatch surfaced immediately as a real crash (`detail.status` reading
`undefined`, because the detail-fetch's mock slot actually got consumed
by the trace-fetch). Fixed by dispatching the mock on the *request URL*
instead of call order — robust to the hooks' actual execution order,
which is React's implementation detail, not this test's business.

### M35 validated

431 backend tests pass (2 new: a live integration test proving
`get_agent_trace()` returns every step ordered across an incident's
run(s), plus its honest `None` for an unknown incident), ruff clean,
import-linter `KEPT` (193 files/781 deps — no new module boundaries).
24 frontend tests pass (3 new: `getAgentTrace`'s envelope-unwrap test, and
two `AgentReasoningPage` component tests — selecting an incident renders
its real trace, and submitting an approval posts the right body and
triggers a real reload), typecheck/lint/build all clean.

Confirmed live, the strongest kind: `GET
.../7056b459-.../agent-trace` against a real M30-era incident returned
all 9 real node steps in order (`parser` → ... → `report`) with their
real confidences, matching exactly what M30's own live validation
recorded; a real `404` for a random UUID. Then a genuine end-to-end
approve: `POST .../approve` against a real `pending_review` test incident
(`action: approve, analyst_id: live-check`) returned a real `200`, and
the incident's own `GET` response immediately reflected `status:
resolved` and a real, non-empty `human_approvals` entry — the exact
write path the frontend's approve form exercises, proven through the raw
HTTP surface first. The rebuilt `frontend` container was confirmed
serving the real transformed `AgentReasoningPage.tsx` module against the
live `backend-api` container. **Phase 8 (Dashboard) is now complete —
all 4 v1 views (Alert Stream, Incident Timeline, MITRE Heatmap, Agent
Reasoning) are real.**

