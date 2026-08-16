"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside `incidents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Proves `get_detail()`'s real SQL, including Module M33's one addition to
it: `human_approvals`, ordered oldest-first, so the Incident Timeline view
can render a real "created -> risk assessed -> decided -> validated ->
approved/overridden -> resolved" lifecycle rather than only the latest
agent-produced state M31 originally stopped at.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from soc_platform.incidents.infrastructure.models import (
    DecisionModel,
    HumanApprovalModel,
    IncidentModel,
    RiskAssessmentModel,
    ValidationModel,
)
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_get_detail_includes_human_approvals_oldest_first() -> None:
    marker = str(uuid.uuid4())[:8]
    incident_id = uuid.uuid4()
    now = datetime.now(UTC)

    async with async_session_factory() as session:
        session.add(
            IncidentModel(
                id=incident_id,
                title=f"test incident {marker}",
                status="resolved",
                primary_asset_id=None,
                primary_actor_id=None,
                ucso_snapshot={},
                preliminary_mitre_candidates=["T1110"],
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            RiskAssessmentModel(
                id=uuid.uuid4(),
                incident_id=incident_id,
                rule_component_score=70.0,
                llm_component_score=80.0,
                final_score=74.0,
                contributing_factors=[],
                is_current=True,
                created_at=now,
            )
        )
        session.add(
            DecisionModel(
                id=uuid.uuid4(),
                incident_id=incident_id,
                source="agent",
                recommended_action="escalate",
                confidence=0.6,
                reasoning="test",
                is_override=False,
                created_at=now,
            )
        )
        session.add(
            ValidationModel(
                id=uuid.uuid4(),
                incident_id=incident_id,
                policy_check_passed=True,
                confidence_check_passed=True,
                permission_check_passed=True,
                hallucination_check_passed=True,
                details={},
                validated_at=now,
            )
        )
        # Two approvals, seeded out of chronological order, so ordering is
        # a real assertion about the query's ORDER BY, not incidental.
        session.add(
            HumanApprovalModel(
                id=uuid.uuid4(),
                incident_id=incident_id,
                analyst_id="analyst.second",
                action="escalate",
                original_recommendation="escalate",
                final_action="escalate",
                reason=None,
                decided_at=now + timedelta(minutes=10),
            )
        )
        session.add(
            HumanApprovalModel(
                id=uuid.uuid4(),
                incident_id=incident_id,
                analyst_id="analyst.first",
                action="override",
                original_recommendation="escalate",
                final_action="suppress",
                reason="known-benign after investigation",
                decided_at=now + timedelta(minutes=1),
            )
        )
        await session.commit()

        repository = SqlAlchemyIncidentRepository(session)
        detail = await repository.get_detail(incident_id)

    assert detail is not None
    assert [a.analyst_id for a in detail.human_approvals] == [
        "analyst.first",
        "analyst.second",
    ]
    assert detail.human_approvals[0].final_action == "suppress"
    assert detail.human_approvals[0].reason == "known-benign after investigation"
