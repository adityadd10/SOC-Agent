"""Requires the live M8 infra stack (Postgres) — belongs in
tests/integration/, not beside knowledge's pure unit tests, per
docs/architecture/02-folder-structure.md §5.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from soc_platform.knowledge.infrastructure.document_loaders import load_all_source_documents
from soc_platform.knowledge.infrastructure.models import PlaybookModel
from soc_platform.knowledge.infrastructure.seed_loader import upsert_playbooks
from soc_platform.platform_core.db import async_session_factory


@pytest.mark.asyncio
async def test_playbook_round_trips_and_is_picked_up_by_document_loaders() -> None:
    playbook_id = str(uuid.uuid4())
    record = {
        "id": playbook_id,
        "title": "Test Playbook",
        "category": "test",
        "version": 1,
        "is_active": True,
        "mitre_techniques": ["T1078"],
        "content": "This is a test playbook. " * 20,
    }

    async with async_session_factory() as session:
        await upsert_playbooks(session, [record])

    async with async_session_factory() as session:
        row = await session.get(PlaybookModel, playbook_id)
        assert row is not None
        assert row.title == "Test Playbook"

        documents = await load_all_source_documents(session)

    matching = [d for d in documents if d.doc_id == playbook_id]
    assert len(matching) == 1
    assert matching[0].mitre_techniques == ("T1078",)


@pytest.mark.asyncio
async def test_inactive_playbook_is_excluded_from_document_loaders() -> None:
    playbook_id = str(uuid.uuid4())
    record = {
        "id": playbook_id,
        "title": "Inactive Playbook",
        "category": "test",
        "version": 1,
        "is_active": False,
        "mitre_techniques": [],
        "content": "inactive content " * 20,
    }

    async with async_session_factory() as session:
        await upsert_playbooks(session, [record])
        documents = await load_all_source_documents(session)

    assert not any(d.doc_id == playbook_id for d in documents)


@pytest.mark.asyncio
async def test_reloading_a_playbook_updates_rather_than_duplicates() -> None:
    playbook_id = str(uuid.uuid4())
    base = {
        "id": playbook_id,
        "title": "Before",
        "category": "test",
        "version": 1,
        "is_active": True,
        "mitre_techniques": [],
        "content": "content " * 20,
    }

    async with async_session_factory() as session:
        await upsert_playbooks(session, [base])
        await upsert_playbooks(session, [{**base, "title": "After"}])

        result = await session.execute(
            select(PlaybookModel).where(PlaybookModel.id == playbook_id)
        )
        rows = result.scalars().all()

    assert len(rows) == 1
    assert rows[0].title == "After"
