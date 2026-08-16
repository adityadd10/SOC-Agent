"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside `incidents`' fake-backed unit tests, per
docs/architecture/02-folder-structure.md §5.

Proves `get_agent_trace()`'s real query — steps ordered by `started_at`
across every `AgentRun` this incident has, not just the latest one — and
its honest `None` for an incident that doesn't exist.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from soc_platform.incidents.infrastructure.models import (
    AgentRunModel,
    AgentRunStepModel,
    IncidentModel,
)
from soc_platform.incidents.infrastructure.repository import SqlAlchemyIncidentRepository
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_get_agent_trace_returns_steps_ordered_across_runs() -> None:
    marker = str(uuid.uuid4())[:8]
    incident_id = uuid.uuid4()
    now = datetime.now(UTC)

    async with async_session_factory() as session:
        session.add(
            IncidentModel(
                id=incident_id,
                title=f"test agent-trace incident {marker}",
                status="resolved",
                primary_asset_id=None,
                primary_actor_id=None,
                ucso_snapshot={},
                preliminary_mitre_candidates=[],
                created_at=now,
                updated_at=now,
            )
        )
        await session.flush()

        run_id = uuid.uuid4()
        session.add(
            AgentRunModel(
                id=run_id,
                incident_id=incident_id,
                status="completed",
                model_used="test-model",
                total_tokens=100,
                total_cost_usd=0.01,
                started_at=now,
                completed_at=now + timedelta(seconds=5),
            )
        )
        await session.flush()

        # Two steps seeded out of order, so ordering is a real assertion
        # about the query's ORDER BY, not incidental insert order.
        session.add(
            AgentRunStepModel(
                id=uuid.uuid4(),
                agent_run_id=run_id,
                node_name="decision",
                input_snapshot={},
                output_snapshot={"recommended_action": "escalate"},
                confidence=0.8,
                evidence=[],
                retrieved_documents={},
                tokens=20,
                cost_usd=0.002,
                started_at=now + timedelta(seconds=2),
                completed_at=now + timedelta(seconds=3),
            )
        )
        session.add(
            AgentRunStepModel(
                id=uuid.uuid4(),
                agent_run_id=run_id,
                node_name="parser",
                input_snapshot={"event": "test"},
                output_snapshot={"summary": "test"},
                confidence=0.7,
                evidence=[{"description": "parsed"}],
                retrieved_documents={},
                tokens=10,
                cost_usd=0.001,
                started_at=now,
                completed_at=now + timedelta(seconds=1),
            )
        )
        await session.commit()

        repository = SqlAlchemyIncidentRepository(session)
        trace = await repository.get_agent_trace(incident_id)

    assert trace is not None
    runs, steps = trace
    assert len(runs) == 1
    assert runs[0].model_used == "test-model"
    assert [s.node_name for s in steps] == ["parser", "decision"]
    assert steps[0].evidence == ({"description": "parsed"},)
    assert steps[1].evidence == ()


@pytest.mark.asyncio
async def test_get_agent_trace_returns_none_for_unknown_incident() -> None:
    async with async_session_factory() as session:
        repository = SqlAlchemyIncidentRepository(session)
        trace = await repository.get_agent_trace(uuid.uuid4())
    assert trace is None
