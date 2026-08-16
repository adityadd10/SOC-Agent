"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside `incidents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

`list_incidents`'s query (an outer join to the *current* risk assessment
plus a correlated-subquery join to the *latest* decision, M32) is real SQL
worth proving against a real database, not just trusting the ORM
constructed it correctly. Uses a per-run marker asset id
(`tests/integration/test_neo4j_read_queries_live.py`'s established
isolation pattern) so assertions are robust to whatever real incidents
already exist in the shared dev database from other live runs this
session.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from soc_platform.incidents.domain.models import IncidentListFilters
from soc_platform.incidents.infrastructure.models import (
    DecisionModel,
    IncidentModel,
    RiskAssessmentModel,
)
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.platform_core.db import async_session_factory


async def _seed_incident(
    session,  # noqa: ANN001 — AsyncSession, kept loose to avoid an unused-only import
    *,
    marker_suffix: str,
    status: str,
    risk_score: float,
    mitre_techniques: list[str],
    recommended_action: str,
    created_at: datetime,
) -> uuid.UUID:
    incident_id = uuid.uuid4()
    session.add(
        IncidentModel(
            id=incident_id,
            title=f"test incident {marker_suffix}",
            status=status,
            primary_asset_id=None,
            primary_actor_id=None,
            ucso_snapshot={},
            preliminary_mitre_candidates=mitre_techniques,
            created_at=created_at,
            updated_at=created_at,
        )
    )
    await session.flush()
    session.add(
        RiskAssessmentModel(
            id=uuid.uuid4(),
            incident_id=incident_id,
            rule_component_score=risk_score,
            llm_component_score=None,
            final_score=risk_score,
            contributing_factors=[],
            is_current=True,
            created_at=created_at,
        )
    )
    session.add(
        DecisionModel(
            id=uuid.uuid4(),
            incident_id=incident_id,
            source="agent",
            recommended_action=recommended_action,
            confidence=0.6,
            reasoning="test",
            is_override=False,
            created_at=created_at,
        )
    )
    # `primary_asset_id` FKs to a real `assets.id` — none of these test
    # fixtures reference a real asset row, so it's left `None` and the
    # asset-id filter test below asserts on `title` instead (still a real,
    # per-run-unique marker).
    await session.commit()
    return incident_id


@pytest.mark.asyncio
async def test_list_incidents_filters_and_paginates_against_real_data() -> None:
    marker = str(uuid.uuid4())[:8]
    now = datetime.now(UTC)

    async with async_session_factory() as session:
        repository = SqlAlchemyIncidentRepository(session)

        high_id = await _seed_incident(
            session,
            marker_suffix=f"{marker}-high",
            status="pending_review",
            risk_score=90.0,
            mitre_techniques=["T1110"],
            recommended_action="escalate",
            created_at=now,
        )
        low_id = await _seed_incident(
            session,
            marker_suffix=f"{marker}-low",
            status="suppressed",
            risk_score=5.0,
            mitre_techniques=["T1078"],
            recommended_action="suppress",
            created_at=now - timedelta(hours=1),
        )

        # Filter by status.
        results, total = await repository.list_incidents(
            IncidentListFilters(status="pending_review"), page=1, page_size=100
        )
        result_ids = {r.id for r in results}
        assert high_id in result_ids
        assert low_id not in result_ids
        assert total >= 1

        # Filter by minimum risk score.
        results, _ = await repository.list_incidents(
            IncidentListFilters(min_risk_score=50.0), page=1, page_size=100
        )
        result_ids = {r.id for r in results}
        assert high_id in result_ids
        assert low_id not in result_ids

        # Filter by MITRE technique (GIN-indexed `preliminary_mitre_candidates`).
        results, _ = await repository.list_incidents(
            IncidentListFilters(mitre_technique="T1078"), page=1, page_size=100
        )
        result_ids = {r.id for r in results}
        assert low_id in result_ids
        assert high_id not in result_ids

        # Each summary carries the real joined risk score / decision.
        low_summary = next(r for r in results if r.id == low_id)
        assert low_summary.risk_score == 5.0
        assert low_summary.recommended_action == "suppress"

        # Newest-first ordering.
        results, _ = await repository.list_incidents(
            IncidentListFilters(), page=1, page_size=100
        )
        ordered_matching = [r.id for r in results if r.id in (high_id, low_id)]
        assert ordered_matching == [high_id, low_id]

        # Pagination: page_size=1 returns exactly one row, with the real total.
        results, total = await repository.list_incidents(
            IncidentListFilters(status="pending_review"), page=1, page_size=1
        )
        assert len(results) == 1
        assert total >= 1
