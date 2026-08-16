# Agents (Layer 6 — LangGraph Orchestrator)

Module M24 built the skeleton: `AgentState`, all 9 node I/O contracts, the
real compiled `langgraph.graph.StateGraph`, and a blank-safe Gemma client —
every node's *body* a deliberately simple, clearly-labeled placeholder.
Module M25 made Parser the first real agent (a genuine, live Gemma call).
Module M26 made Correlation the second: real `MemoryManagerService` graph
queries, no LLM involved. Module M27 made MITRE Mapping the third, and the
first to combine both — real semantic retrieval over real MITRE technique
docs *grounding* a real Gemma selection call. Module M28 made Risk
Assessment the fourth: the node CLAUDE.md's "never trust the LLM alone"
rule was written for — a real, fixed-weight combination of a deterministic
rule score and a live Gemma score, neither one ever substituted for the
other. Module M29 made Decision the fifth: a real, code-enforced risk-band
floor the LLM cannot lower, plus real playbook retrieval grounding —
`auto_remediate_candidate` is finally reachable, and only with a genuine
citation behind it. Module M30 makes Report the sixth and last v1 node
with real logic: a live Gemma call writes the analyst-facing narrative,
grounded strictly in what every upstream node already found, and every
other field is a direct, traceable assembly of the full investigation
record. **This closes out Phase 7's core v1 agent set** — Parser through
Report are all real; the 3 v2 stub nodes (Threat Intelligence,
Investigation, Explanation) keep their v1 placeholder bodies through v1's
whole lifetime by design, per docs/architecture/
01-system-architecture.md's Layer 6 section: their interface is fixed now,
their implementation is v2 scope, not a later v1 module.

## What's here

- `domain/node_results.py` — one output dataclass per node
  (`ParsedContext`, `CorrelationResult`, `MitreMappingResult`,
  `ThreatIntelResult`, `InvestigationResult`, `RiskAssessmentResult`,
  `DecisionResult`, `ExplanationResult`, `ReportResult`). The three v2 stub
  types are their *final* v1 shape; the six v1 types are expected to widen
  (not replace) when their owning module lands real logic — `ParsedContext`
  is the first to do so, gaining `narrative` in M25.
- `domain/agent_state.py` — `AgentState`, the shared `TypedDict` every node
  reads from and writes to (docs/architecture/01-system-architecture.md's
  "shared, append-only `AgentState` instead of agents passing messages
  peer-to-peer" decision). `evidence_log`/`completed_nodes` use
  `Annotated[tuple, operator.add]` reducers — every node returns only its
  own contribution, LangGraph concatenates. `initial_state(ucso)` is the one
  place a fresh state gets constructed.
- `domain/ports.py` — `LlmClient`, the Protocol every LLM-calling node
  depends on. M24 defined only `generate()`; M25 (Parser, the first real
  caller) added `generate_json()` as a first-class method rather than
  per-node text parsing, since JSON-only output is a real Gemini API
  request mode (`response_mime_type="application/json"`, confirmed live
  against Gemma), not something to fake by asking nicely in a prompt.
- `infrastructure/gemma_client.py` — `GemmaClient`, the only concrete
  `LlmClient` and the only module permitted to import `google-genai`
  (mirrors `QdrantVectorStore`/`Neo4jGraphStore`'s "one gateway class"
  pattern). Raises `MissingApiKeyError` **at construction**, eagerly, when
  `GOOGLE_API_KEY` is unset. Both paths are now live-tested: M24 proved the
  blank-key path against a real blank `.env`; M25 proved the present-key
  path with real calls once the user provided one.
- `application/nodes/parser.py` — the first real agent (M25). Structural
  entities (asset/actor/UCSO observables, M24) are always present; a live
  Gemma call additively contributes a one-sentence `narrative` plus any
  entities mentioned in `event.message`/`unmapped` that structural
  extraction missed. Falls back to M24's structural-only behavior — never
  raises — if no `LlmClient` is configured or the call fails for any reason.
  `make_run(llm)` is the closure `graph.py` uses to wire a concrete client
  in without changing `run()`'s directly-testable signature.
- `application/nodes/correlation.py` — the second real agent (M26). No LLM
  — real `MemoryManagerService.blast_radius(asset_id)` ("same asset") and
  `campaign_by_observable(type, value)` for every ip/domain-typed
  observable ("same campaign window"), reusing `knowledge.domain.
  retrieval_models`' own `BlastRadiusNode`/`CampaignMatch` types rather than
  redefining them. Honestly returns empty against real data today — both
  queries traverse `Incident` nodes, which nothing in this build writes yet
  (see "Design decisions" below). `structural_similarity(incident_id)` is
  deliberately not called here — it needs *this* event's own incident id,
  which doesn't exist until something persists one. `make_run(memory)`
  mirrors `parser.make_run(llm)`'s closure pattern exactly.
- `application/nodes/mitre_mapping.py` — the third real agent, and the
  first to need both dependencies (M27). Candidate pool = Layer 4's
  `preliminary_mitre_candidates` ∪ technique IDs from a real
  `MemoryManagerService.retrieve()` semantic search over `knowledge_docs`
  (filtered `doc_type=mitre_technique`). A live Gemma call *selects from*
  that pool — grounded, not free-form: its raw JSON response is validated
  against the pool before use, and any technique ID outside it is dropped
  and logged, never trusted. Falls back to the unranked pool (no LLM
  reasoning, just retrieval + Layer 4) if no `LlmClient` is configured or
  the call fails. `make_run(llm, memory)` closes over both.
- `application/nodes/risk_assessment.py` — the fourth real agent (M28).
  `rule_component_score` is deterministic (severity + TI + geo + asset
  criticality, now also widened with real M26/M27 evidence — a MITRE
  mapping and a campaign correlation each add points). `llm_component_score`
  is a live Gemma call reasoning over the *full* evidence set, producing
  its own 0-100 opinion. `final_score` is a **fixed-weight combination**
  (`_RULE_WEIGHT=0.6`, `_LLM_WEIGHT=0.4`, rule keeps the majority say) —
  applied in code after the LLM call returns, so there is no path for the
  LLM's opinion alone to become the final score even if it tried to, the
  same "mechanism, not a hopeful instruction" pattern M27's hallucination
  check established. Every factor (rule-based or the LLM's own reasoning)
  is recorded as a `ContributingFactor`, matching M4 §3's `risk_assessments.
  contributing_factors` shape exactly. Falls back to rule-only (honest
  `llm_component_score=None`) if no `LlmClient` is configured, the call
  fails, or the returned score is missing/non-numeric/out of `[0,100]`.
- `application/nodes/decision.py` — the fifth real agent (M29). The risk
  band sets a hard **floor** on which actions are even reachable —
  `high`/`critical` restricts the LLM to `{escalate,
  auto_remediate_candidate}` (it structurally cannot downgrade to
  `suppress`), `low`/`medium` restricts it to `{suppress, escalate}` (a
  weak-signal event can never be auto-remediated) — validated against the
  LLM's returned action, not assumed. `auto_remediate_candidate`
  additionally requires at least one real playbook actually retrieved for
  this event (`retrieved_playbook_ids` non-empty); without one, the choice
  is downgraded to `escalate` even if the band allows it — the same
  "grounded, not guessed" mechanism M27 established, applied to actions.
  Falls back to the floor action itself if no `LlmClient`/
  `MemoryManagerService` is configured or the call fails.
- `application/nodes/report.py` — the sixth and last v1 node with real
  logic (M30). A live Gemma call writes `narrative` — an analyst-facing
  synthesis grounded strictly in the evidence every upstream node already
  gathered, explicitly instructed never to invent a fact or recommend a
  different action than Decision already chose. Everything else is a
  direct, traceable assembly, not new reasoning: `contributing_factors`
  (Risk Assessment's breakdown), `decision_reasoning`,
  `retrieved_mitre_candidate_ids`/`retrieved_playbook_ids` (what upstream
  nodes actually retrieved), `evidence_trail` (the full log, not just a
  count), and `confidence` (Decision's own confidence — Report doesn't
  invent a separate one). Falls back to Explanation's stub narrative, then
  a plain templated headline, if no `LlmClient` is configured or the call
  fails. No `MemoryManagerService` dependency — Report assembles, it
  doesn't gather new evidence.
- `application/nodes/*.py` (the remaining 3 v2 stubs) — Threat
  Intelligence, Investigation, Explanation — each exposing `NODE_NAME` and
  an async `run(state) -> dict`, still their final v1 placeholder bodies
  per the architecture doc's explicit "interface fixed now, implementation
  is v2 scope" call.
- `application/graph.py` — `build_graph(llm=None, memory=None)`/
  `compile_graph(llm=None, memory=None)`, the real `StateGraph` wiring, now
  DI'd for Parser's/Risk Assessment's/Report's LLM client, Correlation's
  Memory Manager, and MITRE Mapping's/Decision's use of both. Its module
  docstring documents two real scheduling bugs M24's live validation caught
  — read it before changing this file's edges.
- `interfaces/workers/demo_run_agents_main.py` — composition root: builds a
  real `GemmaClient` (or falls back to `llm=None` if the key is still
  unset) and a real `MemoryManagerService` (real `QdrantVectorStore` +
  `Neo4jGraphStore` + `BgeEmbeddingService`, all closed in a `finally`),
  real UCSOs from real recent `normalized_events` (same `BuildContextUseCase`
  M20 built), and runs each through the real compiled graph. `--limit`
  defaults to 3, not M24's original 10 — every event costs one real Gemma
  call against a free-tier key (Correlation's Qdrant/Neo4j calls are
  self-hosted, no quota concern).

## Graph shape

```
Parser --> Correlation ----------------\
Parser --> MITRE Mapping ---------------+--> Risk Assessment --> Decision
Parser --> Threat Intelligence (stub) --+                            |
Parser --> Investigation (stub) --------/                            v
                                                      Explanation (stub) --> Report
```

Parser fans out to four parallel nodes; all four fan into Risk Assessment
safely because they complete in the same LangGraph superstep. Everything
downstream of Risk Assessment (`decision -> explanation -> report`) is a
single linear chain, not a second fan-in — see below for why.

## Two real bugs, caught only by running this against live data

Both survived every unit test, ruff, mypy-adjacent typing, and
import-linter — because both are about the graph's *runtime scheduling
behavior*, which nothing except actually running the compiled graph
exercises.

1. **Explanation ran before Decision.** The architecture doc's ASCII
   diagram places Explanation on its own line below "Decision --> Report,"
   genuinely ambiguous about its parent. The first version wired
   `risk_assessment -> explanation` (a sibling of Decision, not a
   successor) — `explanation.py` reads `state["decision"]` to build its
   narrative, but as a same-superstep sibling it ran before Decision had
   written anything. Every node-level unit test passed (they check field
   *presence*, not the actual narrative text); `demo_run_agents_main.py`'s
   first real run against live M17 data printed "escalate (risk 60/100
   high). No decision available yet." on every single event — a real,
   visible, wrong output.
2. **The obvious fix introduced a worse bug.** Wiring `decision ->
   explanation` while *also* keeping `decision -> report` (so Report still
   fans in from both) made Report execute **twice** per graph run — because
   Decision and Explanation now complete in different supersteps (Explanation
   depends on Decision), LangGraph doesn't wait for both before firing
   Report; it schedules Report once per incoming edge that fires. Caught by
   `test_graph.py`'s "no duplicate node names" assertion (10 completed
   nodes for a 9-node graph), not by inspection.

The real fix: a single linear chain, `risk_assessment -> decision ->
explanation -> report`, no direct `decision -> report` edge. `AgentState`
is one shared object, not a hop-to-hop message, so Report still reads
`state["decision"]` directly — the edge only needs to guarantee ordering,
which the chain does.

## Design decisions worth stating explicitly

- **No node calls Gemma in M24.** Every node's `run()` is pure/deterministic
  — Parser reads straight off the UCSO, Risk Assessment uses a simple fixed
  rule table, Decision uses a fixed band→action table. This means M24 is
  fully live-validatable *without* `GOOGLE_API_KEY` (still blank — see
  `infra/README.md`), correcting an earlier session-log prediction that
  M24 would be "the first module to actually need" the key. It isn't:
  Module M25 (Parser Agent, the first to do real LLM-driven timeline/entity
  extraction) is.
- **No Postgres persistence yet.** `incidents`/`agent_runs`/`agent_run_steps`
  (`docs/architecture/04-postgres-schema.md` §3) have no writer from this
  module. Earlier modules' docstrings (M20's `HistoricalContext`, M22's
  Incident node, M23's `CampaignMatch`/`StructuralSimilarityMatch`) said
  "Module M24's agents" as shorthand for "Phase 7 agents" generally, not
  this specific skeleton module — persisting a real graph run is a
  `incidents/` bounded-context concern
  (`docs/architecture/02-folder-structure.md`'s own module list) that
  naturally lands once the Report Agent (M30) or the validation layer (M31)
  has real content worth writing. Building that persistence now, before any
  node has real content to persist, would be the same "build ahead of what's
  needed" mistake this project has consistently avoided since M18. **M26
  hit this same gap concretely**: Correlation's two real Memory Manager
  calls are correctly wired but honestly return nothing yet, since neither
  can find an `Incident` node to traverse through.
- **`import-linter`'s knowledge gateway contract now covers `agents.domain`
  and `agents.application`** (`pyproject.toml`), per the contract's own
  standing instruction to extend it the moment these packages exist.
  `KEPT` — no node imports `qdrant_client`/`neo4j` directly; the only
  approved path (once Correlation/MITRE Mapping actually need retrieval,
  M26/M27) is through `knowledge.application.MemoryManagerService`, exactly
  like every other consumer.

## M24 validated

351 backend tests pass (24 new: one unit-test class per node exercising
`run()` directly against a hand-built `AgentState`, `GemmaClient`'s
blank-safe construction guard tested for real against the actual
`google-genai` import, and `test_graph.py` running the real compiled graph
end to end — including the "no duplicate node names" assertion that caught
bug #2 above), ruff clean, import-linter `KEPT` (168 files/613 deps).

Also found and fixed a real, pre-existing flaky test in **Module M23's**
suite (`tests/integration/test_neo4j_read_queries_live.py`) — surfaced only
because this module's validation rebuilt and re-ran the full suite many
times in a row: `test_campaign_by_observable_finds_the_incident_that_involves_it`
derived its per-run IP from `hash(marker) % 250`, a 250-value space `MERGE`d
onto a shared `Observable` node that persists in the live dev Neo4j
instance across every run — a collision was a matter of *when*, not *if*.
Fixed by deriving 2 octets from a `hashlib.sha256` digest instead (62500
possible values), confirmed non-flaky by running that test file three
times in a row after the fix.

Ran `demo_run_agents_main.py` for real against 15 of the most recent live
`normalized_events` rows (real `BuildContextUseCase`-built UCSOs, not test
fixtures): every run completes all 9 nodes exactly once, `escalate`/
`suppress` decisions correctly reflect each event's actual severity/TI/geo
signal (`logon_failed` events scored 60/100 high → escalate;
`console_login` events with no anomaly signal scored 0/100 low →
suppress), and the final report's narrative correctly names the decision
that was actually made — confirming both real bugs above are genuinely
fixed, not just no-longer-failing-the-test-that-happened-to-catch-them.

## M25 validated

The user provided a real (free-tier) `GOOGLE_API_KEY` this module. First
live call immediately caught a real bug: `platform_core/config.py`'s
`gemma_model` default, `gemma-3-27b-it` (a guess from
ai.google.dev/gemma/docs/core, M11), 404s against the real API —
`client.models.list()` showed the two models actually enabled on this key
were `gemma-4-26b-a4b-it` (MoE, ~4B active params) and `gemma-4-31b-it`
(dense). Switched the default to the smaller MoE model to stretch a
free-tier quota across many future agent nodes; confirmed working with a
minimal live call before writing any node logic. Also confirmed live that
Gemma honors `response_mime_type="application/json"` — real JSON-mode
output, not prompt-engineered hopeful text — which is why `generate_json()`
became a first-class `LlmClient` port method instead of per-node parsing.

359 backend tests pass (8 new: 7 fake-`LlmClient` unit tests covering the
success/no-client/call-failure/malformed-response/dedup/closure-wiring
paths, plus one deliberately singular live-Gemma integration test), ruff
clean, import-linter `KEPT` (168 files/622 deps).

Also found and fixed a second real, pre-existing flaky-test bug while
re-running the suite for this module's own validation — this one in
**Module M23's** `test_memory_manager_retrieve_live.py`: its freshness test
ingested near-identical "zebra migration" content on every run and asserted
the fresh doc appeared in an *unfiltered* `top_k=3`, which stopped holding
once enough repeated suite runs (this session has rebuilt/retested many,
many times across M24 and M25) left enough near-duplicate zebra docs in the
live dev Qdrant collection that top_k=3 no longer reliably included the
newest one. Fixed by filtering the retrieval on the fresh doc's own
`doc_id` (a real `VectorStore.search()` capability since M23, previously
only exercised by a different test) — robust to collection growth, while
the `score > 0.5` assertion still proves genuine semantic quality rather
than degenerating into a tautological id lookup.

Ran `demo_run_agents_main.py` for real (`--limit 3` — deliberate, each
event now costs one real Gemma call) against real recent `normalized_events`:
every event correctly triggered a real `POST .../generateContent` (visible
`200 OK` in logs), Gemma's JSON-mode response parsed cleanly every time, and
the resulting narrative honestly reflected each event's actual (in this
data, mundane — literally `"test"`) `message` field rather than inventing
detail — exactly the "additive, never hallucinated" behavior the node was
designed for. Structural entities (asset/actor) were present in every
run's output regardless of what Gemma returned, confirming the LLM truly
can't remove or override structural extraction, only add to it.

## M26 validated

No LLM involved, so no quota concern — the test suite exercises Correlation
more thoroughly than Parser could afford to. 367 backend tests pass (8 new:
6 fake-`MemoryManager` unit tests covering no-memory/asset-present/
asset-absent/observable-type-filtering/real-match-reporting/closure-wiring,
plus 2 live-Neo4j integration tests), ruff clean, import-linter `KEPT`
(168 files/631 deps).

**A near-miss, caught before it ever ran**: while writing the second live
integration test (seeding a synthetic `Incident` fixture to prove a real
campaign match surfaces end to end), the first draft derived its test IP
using the builtin `hash(marker) % 250` — the *exact* bug this same
session had just found and fixed in M23's suite two paragraphs up. Caught
on review before running it once, fixed with the same `hashlib`-derived
62500-value space before it could add a third instance of that bug class
to the live Neo4j instance.

Two live integration tests prove both of Correlation's real states, not
just the empty one: `test_blast_radius_against_a_real_seeded_asset_is_
honestly_empty` confirms the honest current-state answer for a real M18
asset (no `Incident` node exists, so nothing to traverse), and
`test_campaign_match_is_surfaced_end_to_end_through_a_real_node_run` seeds
a minimal synthetic `Incident`/`INVOLVES_OBSERVABLE` fixture (M23's
established pattern) and proves `correlation.run()`'s *real* wiring — not
just `MemoryManagerService` in isolation, which M23 already covered —
correctly surfaces the match, with the right confidence (0.6, "a real
query genuinely ran").

Ran `demo_run_agents_main.py` for real against 3 more live events: every
run's Correlation evidence line correctly reports `0 blast-radius node(s),
0 campaign match(es)` — the honest, confirmed-live answer for this
project's current real data, not an assumption, matching exactly what the
live integration test's first case already proved in isolation.

## M27 validated

375 backend tests pass (8 new: 9 fake-backed unit tests covering
no-dependencies/retrieval-widens-the-pool/LLM-selects-a-subset/
hallucinated-ids-dropped/LLM-failure-fallback/malformed-response-fallback/
no-LLM-call-when-pool-is-empty/closure-wiring, plus one deliberately
singular live test combining a real Gemma call with real Qdrant retrieval),
ruff clean, import-linter `KEPT` (168 files/637 deps).

Ran `demo_run_agents_main.py` for real (`--limit 3`) — and the result is
the clearest evidence yet that "grounded, not free-form" is real behavior,
not just a docstring claim:

- Event 1 (`logon_failed`): Layer 4 preliminary candidates were `T1110`/
  `T1110.001` (real brute-force signature match); real retrieval surfaced
  5 *different*, topically irrelevant techniques (log-tampering, C2
  protocol, privilege escalation — none of them apply to a failed login).
  The LLM's final selection was exactly `['T1110', 'T1110.001']` — it kept
  every genuinely relevant preliminary candidate and correctly rejected
  all 5 irrelevant retrieved ones.
- Events 2-3 (`console_login`, ordinary successful logins): no preliminary
  candidates, and retrieval again surfaced 5 generically-similar-sounding
  but inapplicable techniques. The LLM's final selection was `[]` — it
  didn't force-fit a technique onto a mundane event just because retrieval
  returned *something*.

No hallucinated (out-of-pool) technique IDs were logged in any of the 3
runs. This is real discrimination — the model isn't rubber-stamping
whatever retrieval hands it, and the pool-membership check means even if
it tried to, a hallucinated ID couldn't have reached the report.

## M28 validated

383 backend tests pass (9 new: unit tests covering rule-component widening
from real Correlation/MITRE evidence, the LLM component being weighted
and combined rather than substituted, LLM reasoning recorded as a
`ContributingFactor`, call-failure/out-of-range/non-numeric-score fallback
paths, and closure-wiring, plus one deliberately singular live test), ruff
clean, import-linter `KEPT` (168 files/640 deps).

Ran `demo_run_agents_main.py` for real (`--limit 3`) — the weighted
formula checks out exactly against three independent real Gemma calls:

| Event | rule | llm | final (0.6·rule + 0.4·llm) | actual |
|---|---|---|---|---|
| `logon_failed` #1 | 70 | 90 | 78.0 | **78** |
| `logon_failed` #2 | 70 | 85 | 76.0 | **76** |
| `console_login` | 0 | 5 | 2.0 | **2** |

Every one matches the formula to the decimal — real proof the combination
is genuinely code-enforced, not just documented. And the unit test
`test_llm_component_is_weighted_and_combined_not_substituted` makes the
"never trust the LLM alone" guarantee concrete: even when a fake LLM
returns a score of exactly 0 (the strongest possible "override me" signal
an LLM could send), `final_score` stays above 0 and below
`rule_component_score` — mathematically, a 0.6-weighted rule component can
never be fully silenced by the other 0.4.

## M29 validated

390 backend tests pass (7 new: unit tests covering the floor rejecting a
downgrade attempt, the floor rejecting an upgrade attempt (low-risk auto-
remediation), the citation requirement blocking an uncited
`auto_remediate_candidate`, the same choice succeeding once a real citation
exists, call-failure fallback, and closure-wiring, plus one deliberately
singular live test), ruff clean, import-linter `KEPT` (168 files/645 deps).

**A real bug caught immediately while writing the prompt-construction
code, before it ever ran**: the first draft interpolated
`f"... {risk_assessment.final_score.value:.0f} ... if risk_assessment else
'unknown'\n"` — a Python string literal, not a conditional expression, so
`"if risk_assessment else 'unknown'"` would have been sent to Gemma as
literal prompt text, and worse, `risk_assessment.final_score` would raise
`AttributeError` the moment `state.get("risk_assessment")` was `None` (a
real, reachable case — `decision.run()` already defends against it
everywhere else via `band = ... if risk_assessment else RiskBand.LOW`).
Caught on review before running it once; fixed with an actual `if/else`
expression computed before the f-string.

Ran `demo_run_agents_main.py` for real (`--limit 2` this time, not 3 —
every event now costs 4 real Gemma calls across the whole pipeline, so the
default itself wasn't lowered, but this run was deliberately more
conservative): both the floor and the citation requirement held against
real model output. A `logon_failed` event scored 80/100 (critical band,
`rule=70/llm=95`) — Gemma had 3 real retrieved playbooks available and
chose `escalate` (within the allowed `{escalate,
auto_remediate_candidate}` set, not forced into the more aggressive
option just because it was legally available). A `console_login` event
scored 0/100 (low band) — Gemma chose `suppress` (within the allowed
`{suppress, escalate}` set). Neither run needed the floor's rejection
path to fire, but both prove the *allowed-set* framing itself: the model
was constrained to a small, band-appropriate menu and picked sensibly
within it, exactly the "structural guardrail, not a suggestion" design.

## M30 validated — Phase 7's core v1 agent set is complete

396 backend tests pass (6 new: unit tests covering the LLM narrative path,
the fallback to Explanation's stub narrative, the fallback to a plain
headline on LLM failure, full-field assembly from real upstream state,
and closure-wiring, plus one deliberately singular live test), ruff clean,
import-linter `KEPT` (168 files/649 deps).

Ran `demo_run_agents_main.py` for real (`--limit 2`) and the resulting
report is the clearest evidence yet of "assembles, doesn't invent." A real
`logon_failed` event's full report:

- **`narrative`** (real Gemma prose): *"A high-risk authentication failure
  (78/100) was identified on the Tier 0 asset prod-db-01.corp.local, with
  19 similar events occurring within 24 hours. The activity is mapped to
  MITRE techniques T1110 and T1110.001 and involves a known-malicious TI
  indicator. The incident has been escalated because the event narrative
  is non-descriptive and the available playbook lacks concrete containment
  instructions."* — every single fact in that paragraph (the asset id, the
  criticality tier, the 19-event count, both technique IDs, the TI
  verdict, the escalate decision and *why*) traces directly back to a real
  value already sitting in `AgentState`; nothing was invented.
- **`contributing_factors`** lists all 5 real factors (severity,
  known-malicious TI, critical asset, MITRE mapping, and the LLM's own
  risk reasoning) with their real weights — the same breakdown
  `risk_assessment.py` (M28) computed, not a re-derived summary.
  `decision_reasoning` is Decision's (M29) own reasoning verbatim.
  `retrieved_mitre_candidate_ids`/`retrieved_playbook_ids` are exactly
  what MITRE Mapping (M27) and Decision (M29) actually retrieved.
  `confidence` (1.0) is Decision's own confidence, not a separately
  invented Report-level number.

This is the whole point of Report being an *assembler*: every field in the
example above is one hop away from a citation to the specific upstream
node that actually produced it.

## `GemmaClient.last_usage` — real token usage, added in Module M36

`domain/ports.py` gained `TokenUsage` and `infrastructure/gemma_client.py`
gained `GemmaClient.last_usage`, populated after every real
`generate()`/`generate_json()` call from the actual `google-genai` SDK
response's `usage_metadata` (`prompt_token_count`/`candidates_token_count`/
`total_token_count`) — added for `evaluation/`'s "cost" metric (M36 is the
first module with a real reason to read it), not for any agent node,
which is why it's a side channel a caller reads *after* a call rather than
a widened return type every one of the 5 LLM-calling nodes would have had
to accommodate. `None` (never `0`) when the SDK doesn't report
`usage_metadata` for a given call — an honest "unknown," not a silently
fabricated zero. See `evaluation/README.md` for the full design
(`UsageTrackingLlmClient`, the wrapper that accumulates this across one
event's whole graph run) and why real cost for this model family is a
genuine `$0.00`, not an invented rate.
