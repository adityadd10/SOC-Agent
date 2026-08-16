"""`IncidentRepository` — the one port every writer/reader of the
`incidents` bounded context's tables depends on. One aggregate port rather
than nine table-scoped ones: a LangGraph run's persistence is fundamentally
one atomic write spanning `incidents`/`agent_runs`/`agent_run_steps`/
`risk_assessments`/`decisions`/`reports` (`create_from_agent_run`), and an
approve/override action is a second, smaller atomic write spanning
`human_approvals`/`feedback_events`/an `incidents.status` update
(`record_human_approval`) — splitting these into nine separate
single-table ports would scatter one transaction's writes across nine
method calls with no compiler-enforced guarantee they'd ever be called
together.
"""

from __future__ import annotations

import uuid
from typing import Protocol

from soc_platform.incidents.domain.models import (
    AgentRun,
    AgentRunStep,
    FeedbackEvent,
    HumanApproval,
    Incident,
    IncidentDetail,
    IncidentListFilters,
    IncidentSummary,
    MitreHeatmapFilters,
    MitreTechniqueFrequency,
    PersistedDecision,
    PersistedReport,
    PersistedRiskAssessment,
    Validation,
)


class IncidentRepository(Protocol):
    async def create_from_agent_run(
        self,
        incident: Incident,
        agent_run: AgentRun,
        steps: tuple[AgentRunStep, ...],
        risk_assessment: PersistedRiskAssessment,
        decision: PersistedDecision,
        report: PersistedReport,
    ) -> None:
        """One transaction: the incident row, its agent run, every step in
        that run's real execution trace, and the run's current risk
        assessment/decision/report — everything a completed graph run
        produces, written together or not at all."""
        ...

    async def save_validation(self, validation: Validation) -> None: ...

    async def get_detail(self, incident_id: uuid.UUID) -> IncidentDetail | None:
        """`None` if no incident with this id exists — the honest "not
        found" the router turns into a 404, not a default/placeholder
        object."""
        ...

    async def record_human_approval(
        self, approval: HumanApproval, feedback: FeedbackEvent, new_status: str
    ) -> None:
        """One transaction: the approval decision, the feedback-loop record
        CLAUDE.md's "every analyst override feeds back into knowledge" rule
        needs, and the resulting `incidents.status` transition."""
        ...

    async def list_incidents(
        self, filters: IncidentListFilters, page: int, page_size: int
    ) -> tuple[tuple[IncidentSummary, ...], int]:
        """`GET /api/v1/incidents` (M32) — newest first. Returns the page's
        rows plus the *total* matching count (pre-pagination), matching
        M7 §3's `meta.total` pagination convention."""
        ...

    async def mitre_heatmap(
        self, filters: MitreHeatmapFilters
    ) -> tuple[tuple[MitreTechniqueFrequency, ...], int]:
        """`GET /api/v1/mitre/heatmap` (M34). Returns the raw per-technique
        incident counts plus the *total* incident count matching the date
        filters (regardless of technique) — the denominator the dashboard
        needs to shade a heatmap cell by relative frequency, not just an
        absolute count with nothing to compare it to."""
        ...

    async def get_agent_trace(
        self, incident_id: uuid.UUID
    ) -> tuple[tuple[AgentRun, ...], tuple[AgentRunStep, ...]] | None:
        """`GET /api/v1/incidents/{id}/agent-trace` (M35) — "Full
        `agent_run_steps` trail for this incident's run(s)," M7 §4's exact
        wording, plural "run(s)" honored: every `AgentRun` this incident
        has (v1 only ever produces one via `create_from_agent_run`, but
        the query doesn't assume that), each with its full ordered step
        trail. `None` if no incident with this id exists — the same
        honest "not found" `get_detail()` returns, not a default empty
        trace that would look identical to "ran, but did nothing."
        """
        ...


class IncidentEventPublisher(Protocol):
    """The live-dashboard-update half of `docs/architecture/
    07-kafka-api-contract.md` §2's explicit Kafka-vs-Redis boundary
    decision: pushing a new/updated incident to connected WebSocket
    clients is Redis pub/sub's job, never Kafka's. `PersistAgentRunUseCase`
    and `RecordHumanApprovalUseCase` both take one of these (optional —
    `None` is a legitimate "no live updates wired" configuration, the same
    optional-dependency pattern every DI'd agent node has used since M25).
    """

    async def publish(self, summary: IncidentSummary) -> None: ...
