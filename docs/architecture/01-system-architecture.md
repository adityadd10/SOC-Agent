# 01 — System Architecture

Status: v1 design. Companion docs (`02`–`07`) go one level deeper into folder
structure, schemas, and contracts referenced here.

## 1. Purpose and framing

This platform sits between raw security telemetry and a SIEM. It does not replace a
SIEM and it is not a chatbot layered on top of one — it is the reasoning layer that
decides *what is worth a human analyst's attention* and hands that decision over with
full evidence, not just a verdict. The system is judged on three things: whether its
risk decisions are defensible, whether nothing meaningful gets silently dropped, and
whether an analyst override today makes tomorrow's investigation smarter.

Every layer below exists to serve one of those three properties. Where a layer is
scoped down for v1 (see `CLAUDE.md`), it's scoped down in a way that keeps the
property intact for what *is* built, rather than faking breadth.

## 2. Architecture diagrams

Two views, at two different altitudes. §2.1 is the conceptual 8-layer flow (matches
the project brief, good for explaining *what the system does*). §2.2 is the concrete
container/deployment view — actual services, actual data stores, actual protocols on
the wire (good for explaining *how it's actually built and run*). A reviewer should
be able to go from "what problem does each layer solve" (§2.1) to "what container do
I `docker exec` into to debug this" (§2.2) without a gap.

### 2.1 Logical layer view

```mermaid
flowchart TB
    subgraph L1["Layer 1 — Sources"]
        SRC[Synthetic Event Generator\nAWS · Azure · GCP · Windows · Linux · Firewall · VPN · DNS]
    end

    subgraph L2["Layer 2 — Event Streaming"]
        KAFKA[(Kafka\nraw topics, per source)]
    end

    subgraph L3["Layer 3 — Normalization"]
        NORM[OCSF Mapper\nDedup · Timestamp Norm · Schema Validation]
    end

    subgraph L4["Layer 4 — Context Engine"]
        CTX[Asset Inventory · CMDB · Threat Intel\nMITRE · CVE · GeoIP · IAM · Historical Incidents]
        UCSO[[Unified Security Context Object]]
    end

    subgraph L5["Layer 5 — Organizational Knowledge"]
        MM{{Memory Manager\n— sole access gateway —}}
        QD[(Qdrant\nplaybooks, policies, incidents, MITRE docs)]
        NEO[(Neo4j\nassets, users, incidents, techniques)]
        PG[(PostgreSQL\nsystem of record)]
    end

    subgraph L6["Layer 6 — LangGraph Agent Orchestrator"]
        AGENTS[Parser → Correlation → MITRE Mapping\n→ Risk Assessment → Decision → Report\n(+ 3 stubbed nodes, v2)]
    end

    subgraph L7["Layer 7 — Validation"]
        VAL[Policy · Confidence · Permission · Hallucination Checks]
        HITL[/Human Approval/]
    end

    subgraph L8["Layer 8 — SIEM"]
        SIEM[(SIEM Adapter\nElastic / Wazuh / Splunk)]
        FB[Analyst Feedback]
    end

    SRC --> KAFKA --> NORM --> CTX --> UCSO --> AGENTS
    AGENTS <-.->|retrieval only, never direct| MM
    MM --> QD & NEO & PG
    AGENTS --> VAL --> HITL --> SIEM
    HITL --> FB --> MM
```

### 2.2 Container / deployment view

Every box below is a real container in `infra/docker-compose.yml` (Module M8) or a
real service module in `backend/` (Module M2). Edges are labeled with the actual
protocol/mechanism used, not just "data flows here." The dashed boundary is the
docker-compose network; only the SOC analyst and the downstream SIEM sit outside it.

```mermaid
flowchart TB
    ANALYST(["SOC Analyst"])
    SIEMSYS[("Elastic / Wazuh / Splunk\n— external SIEM —")]

    subgraph PLATFORM["SOC Intelligence Platform — docker-compose network"]
        direction TB

        GEN["Synthetic Event Generator\nPython service"]

        subgraph KAFKACLUSTER["Kafka — KRaft, single broker"]
            RAWTOPICS[["raw.aws · raw.azure · raw.gcp\nraw.windows · raw.linux\nraw.firewall · raw.vpn · raw.dns"]]
            NT[["normalized.events"]]
        end

        NORMSVC["Normalization Service\nKafka consumer group"]
        CTXSVC["Context Engine Service\nFastAPI, async"]

        subgraph SYSTEMSTORE["System-of-Record / Cache"]
            PG[("PostgreSQL\nincidents · alerts · audit log")]
            REDIS[("Redis\ncache · session state")]
        end

        MMSVC{{"Memory Manager Service\n— sole gateway —"}}

        subgraph KNOWLEDGE["Knowledge Stores"]
            QD[("Qdrant\nvector search")]
            NEO[("Neo4j\ngraph")]
        end

        ORCH["LangGraph Orchestrator\nFastAPI app, in-process graph"]
        VALSVC["Validation Service\nPolicy · Confidence · Permission · Hallucination"]
        API["Backend API\nFastAPI — REST + WebSocket"]
        UI["React + TS + Tailwind\nSOC Dashboard"]
    end

    GEN -->|produce| RAWTOPICS
    RAWTOPICS -->|consume| NORMSVC
    NORMSVC -->|produce| NT
    NORMSVC -->|write, async SQL| PG
    NT -->|consume| CTXSVC
    CTXSVC -->|read asset/user/TI/history\nasync SQL| PG
    CTXSVC -->|cache lookups| REDIS
    CTXSVC -->|UCSO, in-process call| ORCH

    ORCH <-->|"retrieve(query, filters)\ninternal REST — never direct"| MMSVC
    MMSVC --> QD
    MMSVC --> NEO
    MMSVC -->|read/write incidents, feedback\nasync SQL| PG

    ORCH -->|AgentState + Report| VALSVC
    VALSVC -->|approved / needs-review| API
    API <-->|REST + WebSocket| UI
    UI -->|approve / override| ANALYST
    ANALYST -->|decision| API
    API -->|forward approved incident\nREST, SIEM adapter| SIEMSYS
    API -->|write feedback, async SQL| PG
    API -.->|feedback write-back| MMSVC

    classDef store fill:#2b2b40,stroke:#8888aa,color:#ffffff
    classDef svc fill:#1f3a5f,stroke:#4d8fd6,color:#ffffff
    classDef gateway fill:#5f1f3a,stroke:#d64d8f,color:#ffffff
    classDef ext fill:#3a3a3a,stroke:#999999,color:#ffffff

    class PG,REDIS,QD,NEO,RAWTOPICS,NT store
    class GEN,NORMSVC,CTXSVC,ORCH,VALSVC,API,UI svc
    class MMSVC gateway
    class ANALYST,SIEMSYS ext
```

**Reading the trust boundary:** the only two edges crossing the docker-compose
boundary are the analyst's browser talking to `API` (REST + WebSocket) and `API`
forwarding an *approved* incident to the external SIEM. Nothing inside the platform —
not the orchestrator, not any agent — has a network path to the outside world other
than through those two edges. That containment is deliberate: it's what makes "every
AI recommendation is auditable" enforceable rather than aspirational, since there's no
side channel for a decision to leave the system unlogged.

**Why `Memory Manager` is drawn as a hexagon and colored apart from the other
services:** visually reinforcing §3's Layer 5 decision — it's a gateway, not a peer
service, and it's the only node with edges into both knowledge stores. Every other
service that needs knowledge-layer data goes through it; nothing else in the diagram
has a direct edge into `Qdrant` or `Neo4j`, which is intentional and worth eyeballing
on the diagram itself, not just reading in prose.

> **Note on reading this diagram literally:** the boxes here are responsibility
> boundaries, not necessarily separate OS processes. `docs/architecture/02-folder-
> structure.md` §1 maps each box to what actually runs as its own container versus
> what runs as an internal module within `backend-api` for v1, and explains why.

## 3. Layer-by-layer design

### Layer 1 — Sources

**v1 scope:** a synthetic event generator producing AWS, Azure, GCP, Windows, Linux,
firewall, VPN, and DNS events across normal / suspicious / malicious behavior classes.
No real cloud accounts, ever — see decision below.

**v2 extension:** EDR telemetry, full multi-cloud parity (e.g. GCP Audit Log
edge cases), live-source connectors.

**Decision — synthetic-only, no real cloud accounts.** Real cloud logging requires
live accounts, credentials, and cost, and produces data we can't label with ground
truth (we wouldn't know which events are actually malicious). A synthetic generator
that *injects* labeled attack patterns into a background of labeled-normal traffic
gives us the one thing a real environment can't: a ground truth to evaluate
precision/recall against in Phase 9. This is a strict improvement for a portfolio
project, not a compromise.

### Layer 2 — Event Streaming

**Choice: Apache Kafka**, single broker, KRaft mode (no Zookeeper), one topic per
source type (topic map is Module M7).

**Alternatives considered:**

| Option | Why not chosen |
|---|---|
| Redis Streams | Simpler to run, but weak replay/retention story and no real consumer-group rebalancing semantics — the project's "event streaming" claim would be thin |
| AWS SQS/Kinesis (managed) | Contradicts "no real cloud accounts"; also couples the demo to a cloud bill |
| Direct DB writes, no broker | Fastest to build, but collapses Layers 1–3 into one service — no backpressure isolation, no independent consumer groups for normalization vs. audit vs. future analytics, and it's the one piece of "how a real SOC pipeline is shaped" that a reviewer will specifically look for |

Kafka is more operational overhead than the alternatives, which is exactly why it's
still worth it here: this project is explicitly meant to demonstrate event streaming
as a discipline, not just get events from A to B. KRaft mode removes the Zookeeper
dependency, which is the main complexity cost, so the overhead is contained.

### Layer 3 — Normalization

Consumes raw per-source topics, maps each source's native schema to **OCSF**
(Open Cybersecurity Schema Framework) classes, deduplicates, normalizes timestamps to
UTC/ISO-8601, validates against the OCSF-aligned schema (Module M3), and writes to a
normalized topic + Postgres.

**Decision — OCSF over a bespoke internal schema.** A bespoke schema is faster to
design but is dead weight the moment this touches a real SIEM — every downstream
consumer (Elastic, Splunk, Wazuh) increasingly speaks OCSF or maps to it natively.
Normalizing to a real standard is what makes Layer 8's "forward to SIEM" step
meaningful rather than cosmetic, and it's a stronger interview artifact than a
one-off schema only this project understands.

**Decision — dedup at normalization, not at the source.** Sources (real or
synthetic) will legitimately emit duplicate/retried events. Deduplicating centrally,
after normalization, means the dedup key is defined once (normalized event hash:
source + entity + action + timestamp bucket) instead of reimplemented per source
generator.

### Layer 4 — Context Engine

Takes a normalized event and enriches it with everything needed to reason about it
*before* it reaches an LLM: which asset/user it touches and how critical that asset
is, whether the source IP has threat-intel history, which MITRE techniques it could
represent, its geographic origin, and whether similar events appeared in past
incidents. Output is the **Unified Security Context Object (UCSO)** — the single
object that Layer 6 agents actually reason over (exact shape: Module M3).

**Decision — enrichment happens before the agents run, not inside an agent.**
It's tempting to let an agent "go look up" asset criticality or threat intel via a
tool call. We deliberately don't: enrichment is deterministic data-layer work (DB
joins, API/mock lookups), not reasoning, and doing it up front means (a) it's testable
without an LLM in the loop, (b) every agent downstream sees the same consistent
context instead of each re-fetching and potentially disagreeing, and (c) it's cheaper
— one enrichment pass instead of N agents each spending tokens on tool calls for the
same lookups.

### Layer 5 — Organizational Knowledge + Memory Manager

Three stores, one gateway:

- **Qdrant** — semantic search over playbooks, policies, past incident writeups,
  analyst notes, MITRE technique descriptions.
- **Neo4j** — relationship traversal: which assets does this user normally touch,
  what's the blast radius from this asset, which past incidents share a technique or
  actor with this one.
- **PostgreSQL** — system of record: incidents, alerts, agent run history, audit log,
  feedback. Not "knowledge" in the RAG sense, but everything else in this layer is
  built on it being consistent.
- **Memory Manager** — the *only* service permitted to query Qdrant or Neo4j. Agents
  call the Memory Manager's retrieval API; they never hold a Qdrant or Neo4j client.

**Decision — the Memory Manager gateway is non-negotiable** (also stated in
`CLAUDE.md`). Reasons, in order of importance:

1. **Auditability.** If retrieval is centralized, every "what did the agent actually
   see before deciding this" question has one place to answer it — the Memory
   Manager's retrieval log. If nine agents each hold their own Qdrant client, that
   log has to be reconstructed after the fact from nine call sites.
2. **Blast radius / injection safety.** An agent that can only call a typed
   `retrieve(query, filters) -> [scored docs]` API cannot be prompt-injected into
   running an arbitrary graph query or vector filter it wasn't meant to. A direct
   client is a much bigger attack surface.
3. **Swappability.** Qdrant could become Weaviate, Neo4j could become a different
   graph engine, without touching a single agent — because agents depend on the
   Memory Manager's interface, not the underlying store.
4. **Cacheable, rate-limitable chokepoint.** One place to add embedding-cache,
   retrieval-result caching, or per-agent rate limits later, instead of nine.

This is the Repository/Facade pattern applied to AI memory, and it's the single
design decision in this project most worth defending in an interview — it's the
difference between "I called a vector DB from LangChain" and "I designed a memory
access boundary."

### Layer 6 — LangGraph Agent Orchestrator

**Graph shape (v1):**

```
Parser
  ├─→ Correlation ──┐
  └─→ MITRE Mapping ─┼─→ Risk Assessment → Decision → Report
      [Threat Intel]─┘         ↑
      [Investigation] ─────────┘ (stub, v2 — feeds richer evidence into Risk Assessment)
                                 [Explanation] (stub, v2 — feeds Report with a dedicated
                                                 narrative pass instead of Report
                                                 generating its own explanation)
```

- **Parser** — entry node. Reads the UCSO, extracts structured fields the rest of the
  graph needs (actors, entities, timeline, candidate alert type), initializes the
  shared `AgentState` and its append-only evidence log.
- **Correlation** — queries the Memory Manager for related past/concurrent events
  (same asset, same actor, same campaign window) and historical incidents with
  similar shape.
- **MITRE Mapping** — maps the event(s) to candidate ATT&CK techniques using rules +
  Memory Manager retrieval over MITRE reference docs, not free-form LLM guessing.
- **Threat Intelligence** *(stub, v2)* — interface defined now (input: entities;
  output: TI verdicts + confidence), implementation deferred. Context Engine (Layer
  4) already supplies baseline TI lookups; this node would add deeper LLM-driven TI
  correlation on top.
- **Investigation** *(stub, v2)* — interface defined now; would perform deeper,
  multi-hop evidence gathering for ambiguous cases before risk scoring.
- **Risk Assessment** — combines correlation evidence, MITRE mapping, asset
  criticality (from UCSO), and TI signal into a scored, explainable risk assessment.
  This is the node where "never trust the LLM alone" is enforced structurally: risk
  score = weighted rule component + LLM reasoning component, not LLM output alone.
- **Decision** — turns a risk assessment into a recommended action (escalate /
  suppress-and-log / auto-remediate-candidate), with confidence and required evidence
  attached.
- **Explanation** *(stub, v2)* — interface defined now; would generate a dedicated
  analyst-facing narrative separate from the Report Agent's structured output.
- **Report** — v1, fully implemented (moved up from v2 per current scope). Assembles
  the final structured investigation report from the full `AgentState`: evidence
  trail, MITRE techniques, risk score breakdown, recommended action, retrieved
  documents, confidence — the object Layer 7/8 and the dashboard all consume.

**Decision — shared, append-only `AgentState` instead of agents passing messages
peer-to-peer.** LangGraph's state-graph model means every node reads from and writes
to one typed state object rather than crafting a message for the "next" agent. This
is what makes the evidence trail free: nothing is discarded between nodes, so the
Report Agent (and the audit log) can reconstruct exactly what every upstream agent
saw and concluded, without re-running anything.

**Decision — stub interfaces are defined in M24, not skipped entirely.** A stub node
in v1 still has its input/output contract fixed and is wired into the graph (as a
pass-through or fixed-confidence placeholder). This means v2 adds an implementation
behind an existing seam instead of restructuring the graph — and it means the graph
topology shown to an interviewer is the real, intended one, not a fake diagram.

### Layer 7 — Validation

Sits between agent output and any action reaching the SIEM or an analyst's approval
queue:

- **Policy Validator** — does the recommended action violate an org policy (e.g.
  "never auto-suppress anything touching a Tier-0 asset")?
- **Confidence Checker** — is confidence above the threshold required for this action
  class? Low-confidence outputs are routed to human review regardless of what the
  Decision Agent recommended.
- **Permission Checker** — is this action within what the platform is allowed to do
  autonomously vs. what requires a human?
- **Hallucination Checker** — does every claim in the report trace back to actual
  retrieved evidence in `AgentState`, or does it assert something unsupported?

All four are rule/structural checks, not another LLM call asked to "double check" —
consistent with "never trust the LLM alone" applying to validation too, not just the
original decision.

**Human Approval** follows validation: the analyst sees the full evidence package
(not just a verdict) and approves, overrides, or escalates. The override is captured
structurally (not just as a log line) so it can be written back into Qdrant/Neo4j via
the Memory Manager.

### Layer 8 — SIEM

A pluggable **SIEM adapter** interface (ports-and-adapters) with one concrete
implementation for v1. Approved/escalated incidents are forwarded in a format the
adapter's target expects; suppressed alerts are **not** forwarded but are logged in
Postgres regardless — suppression is a decision with a record, not a deletion.
Analyst feedback (approve/override) flows back through the Memory Manager to update
Qdrant/Neo4j, closing the loop described in `CLAUDE.md`.

*(Concrete SIEM target for v1 — Elastic vs. Wazuh vs. a local mock sink — is decided
in Module M7 alongside the API contract, not here.)*

## 4. Example: one event's journey

1. Generator emits a synthetic AWS CloudTrail `ConsoleLogin` from an unusual GeoIP,
   tagged internally as "suspicious" (v1 generator knows ground truth; the platform
   does not).
2. Lands on Kafka topic `raw.aws.cloudtrail`.
3. Normalization consumer maps it to OCSF `Authentication` class, dedups, validates,
   writes to `normalized.events` + Postgres, keyed by a normalized event hash.
4. Context Engine enriches: which user, which asset/account criticality, GeoIP
   distance from the user's usual login locations, any TI hits on the source IP,
   any related historical incidents → UCSO.
5. LangGraph runs: Parser extracts structure → Correlation finds two related failed
   logins in the past hour → MITRE Mapping flags `T1078` (Valid Accounts) →
   Risk Assessment combines all of it into a scored, evidenced assessment →
   Decision recommends escalate → Report assembles the full package.
6. Validation: confidence is high enough, no policy violation, action is within
   autonomous bounds for "escalate" (unlike "auto-remediate") → still routes to Human
   Approval because escalation always does in v1.
7. Analyst approves in the dashboard. SIEM adapter forwards the incident. Approval is
   recorded; if the analyst had instead downgraded it, that override would feed back
   into Qdrant (as a corrected example) and Neo4j (as a relationship correction) via
   the Memory Manager.

## 5. Cross-cutting decisions

**Observability (Prometheus/Grafana) — deferred to v2.** The tech stack brief lists
full metrics/dashboarding; for the v1 Pro-plan-scoped build this is cut in favor of
structured logging + a basic `/metrics` endpoint stub in the FastAPI skeleton (M9),
so the seam exists without spending a module on Grafana dashboards that don't change
the core architectural story. Flagged explicitly here rather than silently dropped.

**Platform auth — minimal for v1.** Full IAM/RBAC for the platform itself is out of
scope; the human-approval endpoint is protected by a single API key/basic auth
mechanism for v1, upgraded in v2. This is about protecting *this tool's* admin
surface, distinct from the IAM enrichment data Layer 4 consumes about the monitored
environment.

**Demo-scale, not throughput-scale, infrastructure.** Kafka runs single-broker,
each store runs as a single container, LangGraph runs in-process in the FastAPI app
(no separate agent-worker fleet). The architecture is *shaped* correctly for
horizontal scaling (stateless agent nodes, partitioned Kafka topics, a gateway-backed
knowledge layer) but v1's docker-compose is sized for a laptop, not a cluster. The v2
roadmap (M37) notes what changes to actually scale it.

## 6. What's explicitly out of scope for v1

- Threat Intelligence, Investigation, and Explanation agents (interfaces defined,
  implementation deferred).
- 4 of 8 dashboard views (Threat Intelligence view, Knowledge Search, Analytics,
  full Alert Stream/Analytics combo beyond the 4 shipped).
- Prometheus/Grafana dashboards.
- Multi-provider LLM abstraction exercised with a second provider (interface exists,
  only Gemma is wired).
- Real EDR event generation.
- Full-scale (100k-event) live processing through the agent graph — the generator
  produces the full dataset; the live demo path runs a curated subset.

Each of these has a defined seam to extend into, not a redesign required to add.
