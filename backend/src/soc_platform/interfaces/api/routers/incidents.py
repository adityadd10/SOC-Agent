"""`incidents` router (docs/architecture/07-kafka-api-contract.md §4) — the
first `/api/v1/*` router this codebase has, since M31 is the first module
with a real `IncidentRepository` to serve requests from.

M31 scoped this to exactly its own stated deliverable ("policy/confidence/
permission checks, approve/override endpoint"): `GET /api/v1/incidents/
{id}` and `POST /api/v1/incidents/{id}/approve`. M32 (Alert Stream, the
first dashboard module) adds the third: `GET /api/v1/incidents` (list,
filtered, paginated) — the endpoint an alert-stream table's initial page
load actually needs. `/agent-trace`, `/report` (separate from the detail
response), `/mitre/heatmap`, `/assets`, `/analytics/metrics`, and
`/events` are still real M7 §4 endpoints this router doesn't implement —
each belongs to the dashboard module (M33-M36) that actually needs it.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from soc_platform.incidents.application.record_approval import (
    InvalidApprovalActionError,
    RecordHumanApprovalUseCase,
)
from soc_platform.incidents.domain.errors import IncidentNotFoundError
from soc_platform.incidents.domain.models import (
    AgentRun,
    AgentRunStep,
    IncidentDetail,
    IncidentListFilters,
)
from soc_platform.incidents.infrastructure.redis_publisher import RedisIncidentEventPublisher
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.interfaces.api.envelope import envelope
from soc_platform.interfaces.api.security import require_api_key
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.db import get_db_session

router = APIRouter(
    prefix="/api/v1/incidents", tags=["incidents"], dependencies=[Depends(require_api_key)]
)


class ApprovalRequest(BaseModel):
    """Exactly M7 §4's documented body: `{action, reason?, analyst_id}`."""

    action: str = Field(description="approve | override | escalate | reject")
    analyst_id: str
    reason: str | None = None


async def get_incident_event_publisher() -> AsyncGenerator[RedisIncidentEventPublisher, None]:
    """One Redis connection per request, closed on exit — the same
    per-request lifecycle `get_db_session` already establishes for
    Postgres, applied to the second live store this router touches."""
    settings = get_settings()
    publisher = RedisIncidentEventPublisher(settings.redis_url)
    try:
        yield publisher
    finally:
        await publisher.close()


def _detail_to_dict(detail: IncidentDetail) -> dict:
    incident = detail.incident
    return {
        "id": str(incident.id),
        "title": incident.title,
        "status": incident.status,
        "primary_asset_id": incident.primary_asset_id,
        "primary_actor_id": incident.primary_actor_id,
        "ucso_snapshot": incident.ucso_snapshot,
        "preliminary_mitre_candidates": list(incident.preliminary_mitre_candidates),
        "created_at": incident.created_at.isoformat(),
        "updated_at": incident.updated_at.isoformat(),
        "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
        "risk_assessment": (
            {
                "rule_component_score": detail.current_risk_assessment.rule_component_score,
                "llm_component_score": detail.current_risk_assessment.llm_component_score,
                "final_score": detail.current_risk_assessment.final_score,
                "contributing_factors": list(detail.current_risk_assessment.contributing_factors),
            }
            if detail.current_risk_assessment
            else None
        ),
        "decision": (
            {
                "recommended_action": detail.current_decision.recommended_action,
                "confidence": detail.current_decision.confidence,
                "reasoning": detail.current_decision.reasoning,
                "source": detail.current_decision.source,
                "is_override": detail.current_decision.is_override,
            }
            if detail.current_decision
            else None
        ),
        "report": detail.report.content if detail.report else None,
        "human_approvals": [
            {
                "id": str(approval.id),
                "analyst_id": approval.analyst_id,
                "action": approval.action,
                "original_recommendation": approval.original_recommendation,
                "final_action": approval.final_action,
                "reason": approval.reason,
                "decided_at": approval.decided_at.isoformat(),
            }
            for approval in detail.human_approvals
        ],
        "validation": (
            {
                "policy_check_passed": detail.validation.policy_check_passed,
                "confidence_check_passed": detail.validation.confidence_check_passed,
                "permission_check_passed": detail.validation.permission_check_passed,
                "hallucination_check_passed": detail.validation.hallucination_check_passed,
                "details": detail.validation.details,
            }
            if detail.validation
            else None
        ),
        "agent_run_step_count": len(detail.agent_run_steps),
    }


@router.get("")
async def list_incidents(
    session: AsyncSession = Depends(get_db_session),
    status_filter: str | None = Query(default=None, alias="status"),
    min_risk_score: float | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    asset_id: str | None = Query(default=None),
    mitre_technique: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    """M7 §4's documented filter set (`status`, `min_risk_score`,
    `date_from/to`, `asset_id`, `mitre_technique`) and pagination
    (`?page=&page_size=`, `meta.total`) — the Alert Stream view's (M32)
    initial page load."""
    repository = SqlAlchemyIncidentRepository(session)
    filters = IncidentListFilters(
        status=status_filter,
        min_risk_score=min_risk_score,
        date_from=date_from,
        date_to=date_to,
        asset_id=asset_id,
        mitre_technique=mitre_technique,
    )
    summaries, total = await repository.list_incidents(filters, page, page_size)
    data = [
        {
            "id": str(s.id),
            "title": s.title,
            "status": s.status,
            "primary_asset_id": s.primary_asset_id,
            "risk_score": s.risk_score,
            "recommended_action": s.recommended_action,
            "mitre_techniques": list(s.mitre_techniques),
            "created_at": s.created_at.isoformat(),
            "updated_at": s.updated_at.isoformat(),
        }
        for s in summaries
    ]
    return envelope(data, meta={"total": total, "page": page, "page_size": page_size})


@router.get("/{incident_id}")
async def get_incident(
    incident_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
) -> dict:
    """"Full incident detail: current risk assessment, decision, UCSO
    snapshot" — M7 §4's exact wording for this endpoint."""
    repository = SqlAlchemyIncidentRepository(session)
    detail = await repository.get_detail(incident_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return envelope(_detail_to_dict(detail))


def _trace_to_dict(runs: tuple[AgentRun, ...], steps: tuple[AgentRunStep, ...]) -> dict:
    return {
        "runs": [
            {
                "id": str(run.id),
                "status": run.status,
                "model_used": run.model_used,
                "total_tokens": run.total_tokens,
                "total_cost_usd": run.total_cost_usd,
                "started_at": run.started_at.isoformat(),
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
            for run in runs
        ],
        "steps": [
            {
                "id": str(step.id),
                "agent_run_id": str(step.agent_run_id),
                "node_name": step.node_name,
                "input_snapshot": step.input_snapshot,
                "output_snapshot": step.output_snapshot,
                "confidence": step.confidence,
                "evidence": list(step.evidence),
                "retrieved_documents": step.retrieved_documents,
                "tokens": step.tokens,
                "cost_usd": step.cost_usd,
                "started_at": step.started_at.isoformat(),
                "completed_at": step.completed_at.isoformat(),
            }
            for step in steps
        ],
    }


@router.get("/{incident_id}/agent-trace")
async def get_agent_trace(
    incident_id: uuid.UUID, session: AsyncSession = Depends(get_db_session)
) -> dict:
    """"Full agent_run_steps trail for this incident's run(s) — powers the
    Agent Reasoning dashboard view (M35)" — M7 §4's exact wording. A
    separate endpoint from `GET /{incident_id}` (M31) rather than folded
    into it: the detail response already carries a lightweight
    `agent_run_step_count`, and every step's full `input_snapshot`/
    `output_snapshot`/`retrieved_documents` JSONB is genuinely heavy —
    worth a dedicated call the Alert Stream/Incident Timeline views never
    have to pay for, only the one view that actually renders it.
    """
    repository = SqlAlchemyIncidentRepository(session)
    trace = await repository.get_agent_trace(incident_id)
    if trace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    runs, steps = trace
    return envelope(_trace_to_dict(runs, steps))


@router.post("/{incident_id}/approve")
async def approve_incident(
    incident_id: uuid.UUID,
    body: ApprovalRequest,
    session: AsyncSession = Depends(get_db_session),
    publisher: RedisIncidentEventPublisher = Depends(get_incident_event_publisher),
) -> dict:
    """"Human approval action... writes human_approvals + feedback_events,
    triggers Memory Manager write-back" — M7 §4. The write-back trigger
    itself is a documented future-module gap
    (`incidents/application/record_approval.py`'s module docstring), not
    silently skipped. The live-dashboard-update half ("triggers... " is
    read broadly here to also cover pushing the status change to connected
    Alert Stream clients, M32) is real: every approval republishes this
    incident's updated summary over `/ws/alerts`.
    """
    repository = SqlAlchemyIncidentRepository(session)
    use_case = RecordHumanApprovalUseCase(repository, publisher)
    try:
        approval = await use_case.approve(
            incident_id=incident_id,
            analyst_id=body.analyst_id,
            action=body.action,
            reason=body.reason,
        )
    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        ) from exc
    except InvalidApprovalActionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return envelope(
        {
            "id": str(approval.id),
            "incident_id": str(approval.incident_id),
            "action": approval.action,
            "original_recommendation": approval.original_recommendation,
            "final_action": approval.final_action,
            "decided_at": approval.decided_at.isoformat(),
        }
    )
