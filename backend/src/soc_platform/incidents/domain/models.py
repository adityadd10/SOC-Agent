"""Framework-free domain models for the `incidents` bounded context
(docs/architecture/02-folder-structure.md: "System of record — incidents,
alerts, feedback, audit log — used across modules"), matching
docs/architecture/04-postgres-schema.md §3's table shapes field-for-field.
Module M31 is the first module with a real writer for any of these — every
prior module that mentioned "no incidents table writer yet" (M20's
`HistoricalContext`, M22's Neo4j `Incident` node, M23's `CampaignMatch`/
`StructuralSimilarityMatch`) was waiting for this module specifically, now
that Phase 7's agents (M24-M30) produce real content worth persisting.

One dataclass per table this module writes: `incidents`, `agent_runs`,
`agent_run_steps`, `risk_assessments`, `decisions`, `reports`,
`validations`, `human_approvals`, `feedback_events`. Deliberately excludes
`analyst_notes` (no writer until the same M31 human-approval flow this
module builds gains a free-text notes field — not part of the approve/
override endpoint's own scope, a real "not yet" not a forgotten table).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from soc_platform.shared_kernel.domain.value_objects import DomainValueError


@dataclass(frozen=True, slots=True)
class Incident:
    """M4 §3's `incidents` table — one row per LangGraph run's subject."""

    id: uuid.UUID
    title: str
    status: str  # pending_review | suppressed | escalated | resolved | closed
    primary_asset_id: str | None
    primary_actor_id: str | None
    ucso_snapshot: dict
    preliminary_mitre_candidates: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise DomainValueError("Incident requires a non-empty title")


@dataclass(frozen=True, slots=True)
class AgentRun:
    """M4 §3's `agent_runs` table — one row per LangGraph execution."""

    id: uuid.UUID
    incident_id: uuid.UUID
    status: str  # running | completed | failed
    model_used: str
    total_tokens: int
    total_cost_usd: float
    started_at: datetime
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AgentRunStep:
    """M4 §3's `agent_run_steps` table — the audit-trail backbone. One row
    per node execution, captured from a real `graph.astream(...,
    stream_mode="updates")` trace (`incidents/application/persist_agent_run.py`),
    not reconstructed after the fact from the final merged state.
    """

    id: uuid.UUID
    agent_run_id: uuid.UUID
    node_name: str
    input_snapshot: dict
    output_snapshot: dict
    confidence: float | None
    evidence: tuple[dict, ...]
    retrieved_documents: dict
    tokens: int | None
    cost_usd: float | None
    started_at: datetime
    completed_at: datetime


@dataclass(frozen=True, slots=True)
class PersistedRiskAssessment:
    """M4 §3's `risk_assessments` table."""

    id: uuid.UUID
    incident_id: uuid.UUID
    rule_component_score: float
    llm_component_score: float | None
    final_score: float
    contributing_factors: tuple[dict, ...]
    is_current: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PersistedDecision:
    """M4 §3's `decisions` table. `source="agent"` for every row this
    module's `PersistAgentRunUseCase` writes; `source="analyst"` rows are
    written by the approve/override endpoint when an analyst's decision
    differs from the agent's (`is_override=True`).
    """

    id: uuid.UUID
    incident_id: uuid.UUID
    source: str  # agent | analyst
    recommended_action: str
    confidence: float | None
    reasoning: str
    is_override: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class PersistedReport:
    """M4 §3's `reports` table. `content` is `ReportResult` reshaped into a
    plain JSON-serializable dict — the same shape
    `demo_run_agents_main.py`'s own JSON dump has used since M30.
    """

    id: uuid.UUID
    incident_id: uuid.UUID
    agent_run_id: uuid.UUID
    content: dict
    generated_at: datetime


@dataclass(frozen=True, slots=True)
class Validation:
    """M4 §3's `validations` table — one row per
    `ValidateAgentOutputUseCase` run (`validation/application/validate.py`).
    """

    id: uuid.UUID
    incident_id: uuid.UUID
    policy_check_passed: bool
    confidence_check_passed: bool
    permission_check_passed: bool
    hallucination_check_passed: bool
    details: dict
    validated_at: datetime

    @property
    def all_passed(self) -> bool:
        return (
            self.policy_check_passed
            and self.confidence_check_passed
            and self.permission_check_passed
            and self.hallucination_check_passed
        )


@dataclass(frozen=True, slots=True)
class HumanApproval:
    """M4 §3's `human_approvals` table. `analyst_id` is free-text in v1 per
    the schema doc's own note — a full analyst/user-account model is v2.
    """

    id: uuid.UUID
    incident_id: uuid.UUID
    analyst_id: str
    action: str  # approve | override | escalate | reject
    original_recommendation: str
    final_action: str
    reason: str | None
    decided_at: datetime

    def __post_init__(self) -> None:
        if not self.analyst_id.strip():
            raise DomainValueError("HumanApproval requires a non-empty analyst_id")


@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    """M4 §3's `feedback_events` table — the record that drives the
    knowledge-update loop (CLAUDE.md: "every analyst override feeds back
    into knowledge"). `applied_to_knowledge` stays `False` until a future
    module actually writes the correction back via the Memory Manager —
    the same "record the intent now, wire the consumer later" pattern
    `HistoricalContext`'s incident fields used, applied to write-back
    instead of read.
    """

    id: uuid.UUID
    incident_id: uuid.UUID
    human_approval_id: uuid.UUID
    correction: dict
    applied_to_knowledge: bool
    created_at: datetime
    applied_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class IncidentDetail:
    """Not a table — the read-side aggregate `GET /api/v1/incidents/{id}`
    (docs/architecture/07-kafka-api-contract.md §4) returns: "current risk
    assessment, decision, UCSO snapshot." Assembled by the repository from
    several tables' current rows, never persisted as its own row.

    `human_approvals` (Module M33) is the one addition beyond M31's
    original four fields — the Incident Timeline view needs every analyst
    action on this incident, oldest first, to render a real lifecycle
    (created → risk assessed → decided → validated → approved/overridden
    → resolved), not just the latest agent-produced state M31's detail
    response stopped at.
    """

    incident: Incident
    current_risk_assessment: PersistedRiskAssessment | None
    current_decision: PersistedDecision | None
    report: PersistedReport | None
    validation: Validation | None
    agent_run_steps: tuple[AgentRunStep, ...] = field(default_factory=tuple)
    human_approvals: tuple[HumanApproval, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class IncidentSummary:
    """Not a table — one row of `GET /api/v1/incidents`'s list response
    (docs/architecture/07-kafka-api-contract.md §4), and the exact payload
    shape published to Redis's `incidents.updates` channel
    (`infrastructure/redis_publisher.py`) for `WS /ws/alerts` (M32). One
    type for both, deliberately: the Alert Stream view's initial page load
    (the list endpoint) and every live update it receives afterward (the
    WebSocket) need to render identically, so they share one shape rather
    than two independently-drifting ones.
    """

    id: uuid.UUID
    title: str
    status: str
    primary_asset_id: str | None
    risk_score: float | None
    recommended_action: str | None
    mitre_techniques: tuple[str, ...]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class IncidentListFilters:
    """`GET /api/v1/incidents`'s documented filter set
    (docs/architecture/07-kafka-api-contract.md §4), one field each. All
    optional — an all-`None` instance means "no filtering," not "match
    nothing."
    """

    status: str | None = None
    min_risk_score: float | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    asset_id: str | None = None
    mitre_technique: str | None = None


@dataclass(frozen=True, slots=True)
class MitreTechniqueFrequency:
    """One row of `GET /api/v1/mitre/heatmap`'s aggregation (Module M34) —
    a raw incident count per technique id, computed from tables this
    bounded context owns (`incidents`, `reports`). Deliberately doesn't
    carry the technique's name/tactics: that's `context_engine`'s
    `mitre_techniques` reference table, and the router enriches this raw
    count with it app-side rather than this repository reaching across a
    bounded-context boundary to join it in SQL.
    """

    technique_id: str
    incident_count: int


@dataclass(frozen=True, slots=True)
class MitreHeatmapFilters:
    """`GET /api/v1/mitre/heatmap`'s documented filter set
    (docs/architecture/07-kafka-api-contract.md §4): `date_from/to` plus
    `mapped_by`, which picks *which* technique set gets counted per
    incident — `"preliminary"` (Layer 4's rule-based candidates, cheap,
    GIN-indexed, present on every incident regardless of whether an agent
    ever ran) or `"agent"` (the MITRE Mapping Agent's real grounded
    selection, `reports.content.mitre_techniques` — only present once an
    incident has a completed report). Two genuinely different questions
    ("what did Layer 4 suspect" vs. "what did the agent actually
    conclude"), not two names for the same data.
    """

    date_from: datetime | None = None
    date_to: datetime | None = None
    mapped_by: str = "preliminary"  # preliminary | agent
