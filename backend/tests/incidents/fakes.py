"""In-memory `IncidentRepository`/`IncidentEventPublisher` — what makes
`PersistAgentRunUseCase` and `RecordHumanApprovalUseCase` unit-testable
without a live Postgres or Redis, mirroring every other bounded context's
`fakes.py`.
"""

from __future__ import annotations

import uuid

from soc_platform.incidents.domain.models import (
    AgentRun,
    AgentRunStep,
    FeedbackEvent,
    HumanApproval,
    Incident,
    IncidentDetail,
    IncidentSummary,
    PersistedDecision,
    PersistedReport,
    PersistedRiskAssessment,
    Validation,
)


class FakeIncidentRepository:
    def __init__(self, seed_detail: IncidentDetail | None = None) -> None:
        self.created: list[
            tuple[
                Incident,
                AgentRun,
                tuple[AgentRunStep, ...],
                PersistedRiskAssessment,
                PersistedDecision,
                PersistedReport,
            ]
        ] = []
        self.validations: list[Validation] = []
        self.approvals: list[tuple[HumanApproval, FeedbackEvent, str]] = []
        self._detail_by_id: dict[uuid.UUID, IncidentDetail] = {}
        if seed_detail is not None:
            self._detail_by_id[seed_detail.incident.id] = seed_detail

    async def create_from_agent_run(
        self,
        incident: Incident,
        agent_run: AgentRun,
        steps: tuple[AgentRunStep, ...],
        risk_assessment: PersistedRiskAssessment,
        decision: PersistedDecision,
        report: PersistedReport,
    ) -> None:
        self.created.append((incident, agent_run, steps, risk_assessment, decision, report))
        self._detail_by_id[incident.id] = IncidentDetail(
            incident=incident,
            current_risk_assessment=risk_assessment,
            current_decision=decision,
            report=report,
            validation=None,
            agent_run_steps=steps,
        )

    async def save_validation(self, validation: Validation) -> None:
        self.validations.append(validation)
        existing = self._detail_by_id.get(validation.incident_id)
        if existing is not None:
            self._detail_by_id[validation.incident_id] = IncidentDetail(
                incident=existing.incident,
                current_risk_assessment=existing.current_risk_assessment,
                current_decision=existing.current_decision,
                report=existing.report,
                validation=validation,
                agent_run_steps=existing.agent_run_steps,
            )

    async def get_detail(self, incident_id: uuid.UUID) -> IncidentDetail | None:
        return self._detail_by_id.get(incident_id)

    async def record_human_approval(
        self, approval: HumanApproval, feedback: FeedbackEvent, new_status: str
    ) -> None:
        self.approvals.append((approval, feedback, new_status))
        existing = self._detail_by_id.get(approval.incident_id)
        if existing is not None:
            updated_incident = Incident(
                id=existing.incident.id,
                title=existing.incident.title,
                status=new_status,
                primary_asset_id=existing.incident.primary_asset_id,
                primary_actor_id=existing.incident.primary_actor_id,
                ucso_snapshot=existing.incident.ucso_snapshot,
                preliminary_mitre_candidates=existing.incident.preliminary_mitre_candidates,
                created_at=existing.incident.created_at,
                updated_at=existing.incident.updated_at,
                resolved_at=existing.incident.resolved_at,
            )
            self._detail_by_id[approval.incident_id] = IncidentDetail(
                incident=updated_incident,
                current_risk_assessment=existing.current_risk_assessment,
                current_decision=existing.current_decision,
                report=existing.report,
                validation=existing.validation,
                agent_run_steps=existing.agent_run_steps,
                human_approvals=(*existing.human_approvals, approval),
            )


class FakeIncidentEventPublisher:
    def __init__(self) -> None:
        self.published: list[IncidentSummary] = []

    async def publish(self, summary: IncidentSummary) -> None:
        self.published.append(summary)
