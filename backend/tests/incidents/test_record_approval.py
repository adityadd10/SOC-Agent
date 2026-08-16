"""Unit tests for `RecordHumanApprovalUseCase` against a `FakeIncidentRepository`
seeded with an already-persisted incident.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from soc_platform.incidents.application.record_approval import (
    InvalidApprovalActionError,
    RecordHumanApprovalUseCase,
)
from soc_platform.incidents.domain.errors import IncidentNotFoundError
from soc_platform.incidents.domain.models import (
    Incident,
    IncidentDetail,
    PersistedDecision,
)
from tests.incidents.fakes import FakeIncidentEventPublisher, FakeIncidentRepository

_INCIDENT_ID = uuid.uuid4()


def _seeded_repo(recommended_action: str = "escalate") -> FakeIncidentRepository:
    now = datetime.now(UTC)
    incident = Incident(
        id=_INCIDENT_ID,
        title="test incident",
        status="pending_review",
        primary_asset_id=None,
        primary_actor_id=None,
        ucso_snapshot={},
        preliminary_mitre_candidates=(),
        created_at=now,
        updated_at=now,
    )
    decision = PersistedDecision(
        id=uuid.uuid4(),
        incident_id=_INCIDENT_ID,
        source="agent",
        recommended_action=recommended_action,
        confidence=0.7,
        reasoning="test",
        is_override=False,
        created_at=now,
    )
    detail = IncidentDetail(
        incident=incident,
        current_risk_assessment=None,
        current_decision=decision,
        report=None,
        validation=None,
    )
    return FakeIncidentRepository(seed_detail=detail)


class TestRecordHumanApprovalUseCase:
    async def test_approve_ratifies_the_agent_recommendation(self) -> None:
        repo = _seeded_repo(recommended_action="escalate")
        use_case = RecordHumanApprovalUseCase(repo)

        approval = await use_case.approve(_INCIDENT_ID, "analyst-1", "approve", None)

        assert approval.original_recommendation == "escalate"
        assert approval.final_action == "escalate"
        assert repo.approvals[0][2] == "resolved"  # new_status

    async def test_override_records_a_different_final_action(self) -> None:
        repo = _seeded_repo(recommended_action="escalate")
        use_case = RecordHumanApprovalUseCase(repo)

        approval = await use_case.approve(_INCIDENT_ID, "analyst-1", "override", "false positive")

        assert approval.final_action == "override"
        assert approval.reason == "false positive"
        assert repo.approvals[0][2] == "resolved"

    async def test_escalate_action_sets_status_escalated(self) -> None:
        repo = _seeded_repo()
        use_case = RecordHumanApprovalUseCase(repo)

        await use_case.approve(_INCIDENT_ID, "analyst-1", "escalate", None)

        assert repo.approvals[0][2] == "escalated"

    async def test_reject_action_sets_status_closed(self) -> None:
        repo = _seeded_repo()
        use_case = RecordHumanApprovalUseCase(repo)

        await use_case.approve(_INCIDENT_ID, "analyst-1", "reject", "not a real incident")

        assert repo.approvals[0][2] == "closed"

    async def test_feedback_event_is_recorded_alongside_the_approval(self) -> None:
        repo = _seeded_repo()
        use_case = RecordHumanApprovalUseCase(repo)

        approval = await use_case.approve(_INCIDENT_ID, "analyst-1", "override", "x")

        feedback = repo.approvals[0][1]
        assert feedback.human_approval_id == approval.id
        assert feedback.applied_to_knowledge is False

    async def test_unknown_incident_raises_not_found(self) -> None:
        repo = FakeIncidentRepository()
        use_case = RecordHumanApprovalUseCase(repo)

        with pytest.raises(IncidentNotFoundError):
            await use_case.approve(uuid.uuid4(), "analyst-1", "approve", None)

    async def test_invalid_action_is_rejected_before_any_lookup(self) -> None:
        repo = FakeIncidentRepository()
        use_case = RecordHumanApprovalUseCase(repo)

        with pytest.raises(InvalidApprovalActionError):
            await use_case.approve(uuid.uuid4(), "analyst-1", "delete-everything", None)

    async def test_publishes_the_updated_summary_when_a_publisher_is_configured(self) -> None:
        repo = _seeded_repo(recommended_action="escalate")
        publisher = FakeIncidentEventPublisher()
        use_case = RecordHumanApprovalUseCase(repo, publisher)

        await use_case.approve(_INCIDENT_ID, "analyst-1", "override", "false positive")

        assert len(publisher.published) == 1
        published = publisher.published[0]
        assert published.id == _INCIDENT_ID
        assert published.status == "resolved"
        assert published.recommended_action == "override"
