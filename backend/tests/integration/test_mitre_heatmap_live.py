"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside `incidents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Proves `mitre_heatmap()`'s real SQL — a `jsonb_array_elements_text`
unnest + group-by, hand-verified against the live database before being
wired into `SqlAlchemyIncidentRepository`, not trusted blind — for both
`mapped_by` modes, plus the date-range filter and the `total_incidents`
denominator.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from soc_platform.incidents.domain.models import MitreHeatmapFilters
from soc_platform.incidents.infrastructure.models import (
    AgentRunModel,
    IncidentModel,
    ReportModel,
)
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.platform_core.db import async_session_factory


async def _seed_incident_with_report(
    session,  # noqa: ANN001 — AsyncSession, kept loose to avoid an unused-only import
    *,
    marker_suffix: str,
    preliminary_candidates: list[str],
    agent_techniques: list[str],
    created_at: datetime,
) -> uuid.UUID:
    incident_id = uuid.uuid4()
    session.add(
        IncidentModel(
            id=incident_id,
            title=f"test heatmap incident {marker_suffix}",
            status="resolved",
            primary_asset_id=None,
            primary_actor_id=None,
            ucso_snapshot={},
            preliminary_mitre_candidates=preliminary_candidates,
            created_at=created_at,
            updated_at=created_at,
        )
    )
    await session.flush()

    agent_run_id = uuid.uuid4()
    session.add(
        AgentRunModel(
            id=agent_run_id,
            incident_id=incident_id,
            status="completed",
            model_used="test-model",
            total_tokens=0,
            total_cost_usd=0,
            started_at=created_at,
            completed_at=created_at,
        )
    )
    await session.flush()

    session.add(
        ReportModel(
            id=uuid.uuid4(),
            incident_id=incident_id,
            agent_run_id=agent_run_id,
            content={"summary": "test", "mitre_techniques": agent_techniques},
            generated_at=created_at,
        )
    )
    await session.commit()
    return incident_id


@pytest.mark.asyncio
async def test_mitre_heatmap_aggregates_both_modes_and_respects_date_range() -> None:
    marker = str(uuid.uuid4())[:8]
    technique_a = f"T-{marker}-A"
    technique_b = f"T-{marker}-B"
    now = datetime.now(UTC)
    old = now - timedelta(days=30)

    async with async_session_factory() as session:
        repository = SqlAlchemyIncidentRepository(session)

        await _seed_incident_with_report(
            session,
            marker_suffix=f"{marker}-recent",
            preliminary_candidates=[technique_a, technique_b],
            agent_techniques=[technique_a],
            created_at=now,
        )
        await _seed_incident_with_report(
            session,
            marker_suffix=f"{marker}-old",
            preliminary_candidates=[technique_a],
            agent_techniques=[technique_b],
            created_at=old,
        )

        # Preliminary mode, no date filter: both incidents count.
        frequencies, total = await repository.mitre_heatmap(
            MitreHeatmapFilters(mapped_by="preliminary")
        )
        counts = {f.technique_id: f.incident_count for f in frequencies}
        assert counts[technique_a] == 2
        assert counts[technique_b] == 1
        assert total >= 2

        # Agent mode, no date filter: the agent-selected set differs from
        # preliminary, proving the two modes genuinely query different data.
        frequencies, _ = await repository.mitre_heatmap(MitreHeatmapFilters(mapped_by="agent"))
        counts = {f.technique_id: f.incident_count for f in frequencies}
        assert counts[technique_a] == 1
        assert counts[technique_b] == 1

        # Date range excludes the older incident: technique_a (present on
        # both incidents) drops from 2 to 1 once only the recent one
        # counts — the real, unambiguous signal that `date_from` reached
        # the SQL rather than being silently ignored.
        frequencies, _ = await repository.mitre_heatmap(
            MitreHeatmapFilters(mapped_by="preliminary", date_from=now - timedelta(hours=1))
        )
        counts = {f.technique_id: f.incident_count for f in frequencies}
        assert counts[technique_a] == 1
