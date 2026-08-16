"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside context_engine's pure unit tests, per
docs/architecture/02-folder-structure.md §5.
"""

from __future__ import annotations

import pytest

from soc_platform.context_engine.infrastructure.repository import (
    SqlAlchemyMitreTechniqueRepository,
)
from soc_platform.context_engine.infrastructure.seed_loader import upsert_mitre_techniques
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_technique_round_trips_and_list_all_includes_it() -> None:
    record = {
        "id": "T9999.999",
        "name": "Test Technique",
        "tactics": ["Execution"],
        "description": "A fixture technique for this test only.",
    }

    async with async_session_factory() as session:
        await upsert_mitre_techniques(session, [record])

    async with async_session_factory() as session:
        repo = SqlAlchemyMitreTechniqueRepository(session)
        found = await repo.get("T9999.999")
        missing = await repo.get("T0000")
        everything = await repo.list_all()

    assert found is not None
    assert found.name == "Test Technique"
    assert found.tactics == ("Execution",)
    assert missing is None
    assert any(t.technique_id == "T9999.999" for t in everything)


@pytest.mark.asyncio
async def test_reloading_the_same_technique_id_updates_rather_than_duplicates() -> None:
    base = {
        "id": "T9998.999",
        "name": "Before",
        "tactics": ["Execution"],
        "description": "d",
    }

    async with async_session_factory() as session:
        await upsert_mitre_techniques(session, [base])

    async with async_session_factory() as session:
        await upsert_mitre_techniques(session, [{**base, "name": "After"}])

    async with async_session_factory() as session:
        repo = SqlAlchemyMitreTechniqueRepository(session)
        found = await repo.get("T9998.999")

    assert found is not None
    assert found.name == "After"
