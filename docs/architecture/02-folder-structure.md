# 02 — Folder Structure

Status: v1 design. Depends on the deployment topology and dependency-direction rules
below being followed by every later module — this doc is what M9 (backend skeleton)
and M10 (frontend skeleton) build against.

## 1. Deployment topology — resolving what's a container vs. a module

Module M1's container diagram (§2.2) draws `Memory Manager`, `LangGraph
Orchestrator`, `Context Engine`, and `Validation` as distinct boxes with labeled
edges between them, including "internal REST" between the orchestrator and the
Memory Manager. That's the right way to draw *responsibility boundaries*, but it
doesn't by itself mean each box is a separate OS process — and for v1, most of them
aren't. This section is the missing mapping between "logical box in the diagram" and
"what actually runs."

**Decision: modular monolith for v1, decomposable into real microservices in v2
without a rewrite.**

| M1 diagram box | v1 reality |
|---|---|
| Generator | **Separate container.** Not part of request/response flow, runs continuously producing to Kafka — belongs on its own lifecycle. |
| Normalization Service | **Separate container** (a worker process, not an HTTP service). Kafka consumer loops are long-running and don't fit FastAPI's request lifecycle; isolating it means a slow/crashed consumer can't take the API down with it. |
| Context Engine, Memory Manager, LangGraph Orchestrator, Validation, Backend API | **One container** (`backend-api`) — internal Python modules communicating via direct calls through typed interfaces (Protocols) and dependency injection, not HTTP. |
| Frontend | Separate container (dev server in v1, would be a static build behind nginx in production). |

**Why not real microservices for all of them:** every extra network hop between
Context Engine → Memory Manager → Orchestrator → Validation is a service to
containerize, health-check, version, and debug across a network boundary — for a
5-agent-graph handling one incident at a time in a demo, that's the distributed-
systems tax paid for zero benefit. ["Monolith first"](https://martinfowler.com/bliki/MonolithFirst.html)
is the correct call here: pay for network boundaries only where something concrete
demands it (the generator's independent lifecycle; the consumer's different runtime
model), not for every logically-distinct responsibility.

**Why this isn't a contradiction of "agents never access Qdrant/Neo4j directly":**
that rule is enforced at the *code* level, not the *network* level — no module
outside `knowledge/` is permitted to import a Qdrant or Neo4j client, full stop
(enforced by import-linter rules, §3 below). A network hop would enforce the same
rule less efficiently. The gateway is a module boundary now; because agents already
depend only on `knowledge`'s public interface (never its internals), extracting
Memory Manager into its own container later is a deployment change, not a code
change — the "internal REST" label in M1's diagram describes the *shape* the
interface has (request in, scored results out) so that extraction stays cheap
whenever it's actually needed.

## 2. Backend layout — two options considered

**Option A — layer-first.** Top-level `domain/`, `application/`, `infrastructure/`,
`interfaces/`, each containing subfolders per bounded context (e.g.
`domain/events/`, `domain/knowledge/`, `application/knowledge/`, ...).

**Option B — feature-first, layered within each module.** Top-level folder per
bounded context (`events/`, `normalization/`, `context_engine/`, `knowledge/`,
`agents/`, `validation/`, `incidents/`, `siem/`, `generator/`), each internally split
into `domain/ → application/ → infrastructure/`.

| | Option A | Option B |
|---|---|---|
| Textbook Clean Architecture purity | Very explicit | Slightly less canonical, same dependency rule enforced per-module instead of globally |
| Navigating "everything about the Memory Manager" | Scattered across 3 far-apart top-level dirs | One folder |
| Matches M1's container diagram | Indirectly | Directly — each folder is a diagram box |
| Extracting a module into a real microservice later | Requires re-collecting files from 4 places | Move one folder |
| "Every module independently testable" (project requirement) | True in principle, awkward in practice (tests still need to reach across dirs) | True in practice — `pytest knowledge/` runs a self-contained slice |

**Decision: Option B.** It's the layout that keeps the v1→v2 extraction path (§1)
actually cheap, and it's what makes the "independently testable module" requirement
concrete rather than aspirational.

## 3. Backend tree (v1)

```
backend/
├── pyproject.toml
├── alembic/                          # Postgres migrations (Module M4 schema lands here)
├── src/soc_platform/
│   ├── shared_kernel/                 # cross-cutting, framework-free value objects
│   │   └── domain/                    # Evidence, Confidence, RiskScore, EntityRef, MitreTechniqueId...
│   ├── platform_core/                 # composition root
│   │   ├── config.py                  # settings (env-driven)
│   │   ├── container.py               # DI wiring — the only place concrete infra
│   │   │                              #   implementations get bound to interfaces
│   │   ├── logging.py
│   │   └── app.py                     # FastAPI app factory; assembles every module's router
│   │
│   ├── events/                        # Layer 1/2 data contracts (Module M3's home)
│   │   ├── domain/                    # RawEvent, NormalizedEvent, OCSF value objects
│   │   ├── application/               # (thin — mostly schema + validation, no use cases yet)
│   │   └── infrastructure/            # Kafka message (de)serialization
│   │
│   ├── normalization/                 # Layer 3
│   │   ├── domain/                    # dedup key policy, validation rules (pure functions)
│   │   ├── application/               # NormalizeEventUseCase
│   │   └── infrastructure/            # Kafka consumer, per-source OCSF mappers
│   │
│   ├── context_engine/                # Layer 4
│   │   ├── domain/                    # AssetCriticality, UCSO entity
│   │   ├── application/               # BuildContextUseCase
│   │   └── infrastructure/            # asset/user repos, TI/GeoIP adapters (mocked in v1)
│   │
│   ├── knowledge/                     # Layer 5 — Memory Manager gateway lives here
│   │   ├── domain/                    # RetrievalQuery, RetrievedDocument, GraphRelationship
│   │   │                              #   — Protocols/ports; this is what agents import
│   │   ├── application/               # MemoryManagerService — the ONLY class in the
│   │   │                              #   codebase permitted to hold a Qdrant or Neo4j client
│   │   └── infrastructure/            # QdrantAdapter, Neo4jAdapter, PostgresIncidentRepo
│   │
│   ├── agents/                        # Layer 6 — LangGraph orchestrator
│   │   ├── domain/                    # AgentState, evidence log, node I/O contracts
│   │   │                              #   (incl. the 3 stub interfaces, defined not implemented)
│   │   ├── application/
│   │   │   ├── graph.py               # LangGraph wiring
│   │   │   └── nodes/                 # one file per agent: parser.py, correlation.py,
│   │   │                              #   mitre_mapping.py, risk_assessment.py, decision.py,
│   │   │                              #   report.py, and the 3 stubs
│   │   └── infrastructure/            # Gemma client wrapper (google-genai SDK)
│   │
│   ├── validation/                    # Layer 7
│   │   ├── domain/                    # policy rule types
│   │   ├── application/               # PolicyValidator, ConfidenceChecker,
│   │   │                              #   PermissionChecker, HallucinationChecker
│   │   └── infrastructure/            # policy config loader
│   │
│   ├── incidents/                     # System of record — incidents, alerts,
│   │   ├── domain/                    #   feedback, audit log (used across modules)
│   │   ├── application/
│   │   └── infrastructure/            # SQLAlchemy models + repositories
│   │
│   ├── siem/                          # Layer 8 adapter
│   │   ├── domain/                    # SiemAdapter port
│   │   ├── application/
│   │   └── infrastructure/            # concrete adapter (target decided in M7)
│   │
│   ├── generator/                     # synthetic event generator — own container (§1)
│   │   ├── domain/                    # behavior classes, scenario definitions
│   │   ├── application/               # generation orchestration
│   │   └── infrastructure/            # Kafka producer, per-source event builders
│   │
│   └── interfaces/                    # delivery mechanisms — the only place that may
│       ├── api/                       #   depend on FastAPI/HTTP concerns
│       │   └── routers/               # one router module per bounded context
│       ├── ws/                        # WebSocket handlers (live alert stream)
│       └── workers/                   # process entrypoints: normalization_worker.py,
│                                       #   generator_main.py
│
├── tests/
│   ├── <mirrors src/ — unit tests colocated per module, e.g. tests/knowledge/>
│   └── integration/                   # cross-module flows (event → ... → report)
└── Dockerfile                         # one image, multiple entrypoints via CMD override
                                        #   (api / normalization-worker / generator)
```

### Dependency direction (enforced, not just documented)

Within every module: `domain` has zero framework imports (no FastAPI, no
SQLAlchemy, no Qdrant/Neo4j/google-genai SDKs — plain Python + `shared_kernel` only).
`application` imports `domain` and calls out to infrastructure **only through
domain-defined interfaces**, never by importing a concrete infrastructure class.
`infrastructure` implements those interfaces and is the only place external
libraries are imported. `interfaces/` (routers, WebSocket handlers, workers) imports
`application` layers only, and is where the DI container in `platform_core`
actually wires concrete infrastructure to the interfaces that need them.

**The one rule that matters most:** nothing outside `knowledge/infrastructure/` may
import `qdrant_client` or `neo4j`. Not `agents/`, not `interfaces/`, nowhere else.
This is enforced two ways: (1) `import-linter` contracts checked in CI (added in
M9), forbidding those imports outside `knowledge/`; (2) it's mechanically true by
construction if every other module only ever imports `knowledge.domain` (the
Protocol) and gets a working implementation injected by `platform_core.container` —
there's no import path to reach the concrete adapter from anywhere else.

## 4. Frontend layout

Same reasoning as backend Option B, adapted to a React app — **feature-sliced**
rather than "everything in `components/`":

```
frontend/
├── package.json / tsconfig.json / tailwind.config.ts / vite.config.ts
├── src/
│   ├── app/                   # routing, providers, shell layout
│   ├── shared/                 # design-system components, hooks, api client
│   │   ├── ui/
│   │   ├── hooks/
│   │   └── api/                # typed REST + WebSocket client, generated/kept in
│   │                            #   sync with backend/interfaces/api schemas
│   ├── entities/                # typed domain models mirroring backend contracts:
│   │                            #   Incident, Alert, AgentState, Evidence, RiskScore
│   ├── features/
│   │   ├── alert-stream/        # v1
│   │   ├── incident-timeline/   # v1
│   │   ├── mitre-heatmap/       # v1
│   │   ├── agent-reasoning/     # v1 — trace viewer + approve/override action
│   │   ├── knowledge-search/    # v2 (folder reserved, not built)
│   │   ├── analytics/           # v2
│   │   └── threat-intel/        # v2
│   │       # each feature: components/, hooks/, api.ts, types.ts
│   └── main.tsx
└── tests/
```

## 5. Testing conventions

- Unit tests live beside the module they test (`tests/<module>/`), run independently
  per module — matches the project requirement that every module is independently
  testable, literally: `pytest backend/tests/knowledge` should never require Kafka,
  Postgres, or any other module's fixtures to pass.
- `tests/integration/` holds the handful of tests that intentionally cross module
  boundaries (e.g. one synthetic event through the full pipeline to a Report) —
  these are allowed to spin up the docker-compose stack; unit tests are not.
- Frontend: colocated `*.test.tsx` per component/feature, no separate mirror tree.

## 6. Repo layout confirmation

Monorepo (already established in M0: `backend/`, `frontend/`, `infra/`, `docs/`,
`data/` under one root) is confirmed as the right call here over polyrepo — a
solo/portfolio-scale project gains nothing from repo-sync overhead across services
that all move together, and a single repo keeps `docs/architecture/` as one
coherent source of truth alongside the code it describes.
